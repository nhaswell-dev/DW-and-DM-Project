"""Load one dated CarGurus CSV (a first-seen cohort) into the cargurus_dw star schema.

Ported from the Phase 2 loader (load_one_csv.py): one transaction per file,
an identical file (same SHA-256) is skipped, and a different file for a date
that is already loaded is refused unless allow_date_revision is set.
"""

from __future__ import annotations

import csv
import hashlib
import re
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from etl.parsing import (as_bool, as_datetime, as_decimal, as_id, as_int, clean, digest,
                         high_inventory_age)
from etl.regions import census_region

REQUIRED_COLUMNS = {"listingid", "daysonmarket", "_firstseenat"}
VEHICLE_PROFILE = ("year", "make", "model", "trim", "bodystyle", "fueltype", "drivetrain",
                   "transmission", "engine", "vehiclecondition")
DEALER_PROFILE = ("sellertype", "isfranchisedealer", "sellersalesstatus", "sellerrating", "sellerreviewcount")

Row = dict[str, str | None]


class DateAlreadyLoadedError(Exception):
    """A different file for this date is already loaded."""


@dataclass
class Snapshot:
    date: date
    sha256: str
    rows: list[Row]
    headers: list[str]


@dataclass
class LoadResult:
    status: str  # "LOADED" or "SKIPPED"
    rows: int
    source_file_id: int | None


def read_snapshot(path: Path) -> Snapshot:
    """Parse YYYY-MM-DD.csv; row keys are the headers stripped and casefolded, values clean()ed."""
    match = re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem)
    if not match or path.suffix != ".csv":
        raise ValueError(f"{path.name}: CSV filename must be exactly YYYY-MM-DD.csv")
    data = path.read_bytes()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path.name}: CSV has no header row")
        headers = list(reader.fieldnames)
        missing = REQUIRED_COLUMNS - {h.strip().casefold() for h in headers if h}
        if missing:
            raise ValueError(f"{path.name}: missing required columns: {', '.join(sorted(missing))}")
        rows = [{key.strip().casefold(): clean(value) for key, value in raw.items() if key} for raw in reader]
    return Snapshot(date.fromisoformat(path.stem), hashlib.sha256(data).hexdigest(), rows, headers)


def _insert_date(cursor, day: date) -> int:
    date_key = int(day.strftime("%Y%m%d"))
    cursor.execute(
        """INSERT IGNORE INTO dim_date
           (date_key, full_date, calendar_year, calendar_quarter, month_number, month_name,
            iso_week, day_of_month, day_of_week, day_name)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (date_key, day, day.year, (day.month - 1) // 3 + 1, day.month, day.strftime("%B"),
         day.isocalendar().week, day.day, day.isoweekday(), day.strftime("%A")))
    return date_key


def _vehicle_key(cursor, row: Row, cache: dict[str, int]) -> int | None:
    attrs = [as_int(row.get("year"))] + [clean(row.get(k)) for k in VEHICLE_PROFILE[1:]]
    if all(v is None for v in attrs):
        return None
    profile_hash = digest(attrs)
    if profile_hash not in cache:
        cursor.execute(
            """INSERT IGNORE INTO dim_vehicle
               (vehicle_profile_hash, model_year, make, model, trim_name, body_style, fuel_type,
                drivetrain, transmission, engine, vehicle_condition)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (profile_hash, *attrs))
        cursor.execute("SELECT vehicle_key FROM dim_vehicle WHERE vehicle_profile_hash=%s", (profile_hash,))
        cache[profile_hash] = int(cursor.fetchone()[0])
    return cache[profile_hash]


def _dealer_key(cursor, row: Row, cache: dict[tuple[str, str], int]) -> int | None:
    seller_id = as_id(row.get("sellerid"))
    attrs = [clean(row.get("sellertype")), as_bool(row.get("isfranchisedealer")),
             clean(row.get("sellersalesstatus")), as_decimal(row.get("sellerrating")),
             as_int(row.get("sellerreviewcount"))]
    if seller_id is None and all(v is None for v in attrs):
        return None
    profile_hash = digest(attrs)
    seller_id = seller_id or f"UNKNOWN:{profile_hash[:32]}"
    cache_key = (seller_id, profile_hash)
    if cache_key not in cache:
        cursor.execute(
            """INSERT IGNORE INTO dim_dealer
               (seller_id, dealer_profile_hash, seller_name, seller_type, is_franchise_dealer,
                seller_sales_status, seller_rating, seller_review_count)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (seller_id, profile_hash, clean(row.get("sellername")), *attrs))
        cursor.execute("SELECT dealer_key FROM dim_dealer WHERE seller_id=%s AND dealer_profile_hash=%s", cache_key)
        cache[cache_key] = int(cursor.fetchone()[0])
    return cache[cache_key]


def _location_key(cursor, row: Row, cache: dict[str, int]) -> int | None:
    country, state, city, postal = (clean(row.get(k)) for k in
                                    ("sellercountry", "sellerstate", "sellercity", "sellerpostalcode"))
    if all(v is None for v in (country, state, city, postal)):
        return None
    natural_key = digest([country, state, city, postal])
    if natural_key not in cache:
        cursor.execute(
            """INSERT IGNORE INTO dim_location
               (location_natural_key, seller_country, seller_state, census_region, seller_city,
                seller_postal_code, seller_latitude, seller_longitude)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (natural_key, country, state, census_region(state), city, postal,
             as_decimal(row.get("sellerlatitude"), 6), as_decimal(row.get("sellerlongitude"), 6)))
        cursor.execute("SELECT location_key FROM dim_location WHERE location_natural_key=%s", (natural_key,))
        cache[natural_key] = int(cursor.fetchone()[0])
    return cache[natural_key]


FACT_INSERT = """INSERT INTO fact_listing
  (first_seen_date_key, source_file_id, source_row_number, listing_id, vehicle_key, dealer_key, location_key,
   first_seen_at, last_seen_at, mileage, days_on_market, days_at_dealer, price_differential, deal_rating_key,
   accident_count, owner_count, has_vehicle_history_report, images_count, options_count, high_inventory_age)
  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"""


def load_file(conn, path: Path, source_export: str, *, allow_date_revision: bool = False) -> LoadResult:
    """Load one file in a single transaction; any error rolls the whole file back."""
    snapshot = read_snapshot(path)
    if conn.in_transaction:
        raise RuntimeError("load_file needs a connection with no open transaction (commit or roll back first)")
    conn.start_transaction()
    try:
        with closing(conn.cursor()) as cursor:
            cursor.execute("SELECT source_file_id, load_status FROM etl_source_file WHERE file_sha256=%s",
                           (snapshot.sha256,))
            existing = cursor.fetchone()
            if existing and existing[1] == "LOADED":
                conn.rollback()
                return LoadResult("SKIPPED", 0, int(existing[0]))
            if not allow_date_revision:
                cursor.execute("SELECT source_file_name FROM etl_source_file "
                               "WHERE source_date=%s AND load_status='LOADED'", (snapshot.date,))
                prior = cursor.fetchone()
                if prior:
                    raise DateAlreadyLoadedError(
                        f"a different file for {snapshot.date} is already loaded ({prior[0]}); "
                        "choose one canonical file per date or pass allow_date_revision")

            cursor.execute(
                """INSERT INTO etl_source_file
                   (source_file_name, source_date, source_export_name, file_sha256, source_row_count,
                    loaded_row_count, load_status) VALUES (%s,%s,%s,%s,%s,0,'PENDING')""",
                (path.name, snapshot.date, source_export, snapshot.sha256, len(snapshot.rows)))
            source_file_id = int(cursor.lastrowid)
            date_key = _insert_date(cursor, snapshot.date)
            vehicles: dict[str, int] = {}
            dealers: dict[tuple[str, str], int] = {}
            locations: dict[str, int] = {}

            fact_rows = []
            for row_number, row in enumerate(snapshot.rows, start=1):
                dom = as_int(row.get("daysonmarket"))
                fact_rows.append((
                    date_key, source_file_id, row_number, as_id(row.get("listingid")),
                    _vehicle_key(cursor, row, vehicles), _dealer_key(cursor, row, dealers),
                    _location_key(cursor, row, locations),
                    as_datetime(row.get("_firstseenat")), as_datetime(row.get("_lastseenat")),
                    as_int(row.get("mileage")), dom, as_int(row.get("daysatdealer")),
                    as_decimal(row.get("pricedifferential")), clean(row.get("dealratingkey")),
                    as_int(row.get("accidentcount")), as_int(row.get("ownercount")),
                    as_bool(row.get("hasvehiclehistoryreport")), as_int(row.get("imagescount")),
                    as_int(row.get("optionscount")), high_inventory_age(dom),
                ))
            if fact_rows:
                cursor.executemany(FACT_INSERT, fact_rows)
            if len(fact_rows) != len(snapshot.rows):
                raise RuntimeError(f"{path.name}: source-to-fact row count reconciliation failed")
            cursor.execute(
                """UPDATE etl_source_file SET loaded_row_count=%s, load_status='LOADED',
                   loaded_at=CURRENT_TIMESTAMP, load_message='Loaded and reconciled by etl.loader'
                   WHERE source_file_id=%s""", (len(fact_rows), source_file_id))
        conn.commit()
        return LoadResult("LOADED", len(fact_rows), source_file_id)
    except Exception:
        conn.rollback()
        raise
