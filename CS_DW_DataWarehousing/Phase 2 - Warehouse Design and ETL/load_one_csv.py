#!/usr/bin/env python3
"""Load one dated CarGurus CSV snapshot into cargurus_dw."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED_COLUMNS = {"listingid", "daysonmarket"}


def clean(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.casefold() in {"null", "none", "nan", "n/a", "[premium]"}:
        return None
    return text


def as_int(value: object) -> int | None:
    text = clean(value)
    if text is None:
        return None
    try:
        number = Decimal(text.replace(",", "").replace("$", ""))
        if number != number.to_integral_value():
            return None
        return int(number)
    except InvalidOperation:
        return None


def as_decimal(value: object, scale: int = 2) -> Decimal | None:
    text = clean(value)
    if text is None:
        return None
    try:
        quantum = Decimal("1").scaleb(-scale)
        return Decimal(text.replace(",", "").replace("$", "")).quantize(quantum)
    except InvalidOperation:
        return None


def as_bool(value: object) -> int | None:
    text = clean(value)
    if text is None:
        return None
    truth = {"true": 1, "1": 1, "yes": 1, "y": 1}
    falsity = {"false": 0, "0": 0, "no": 0, "n": 0}
    return truth.get(text.casefold(), falsity.get(text.casefold()))


def digest(values: list[object]) -> str:
    payload = json.dumps(values, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def read_snapshot(path: Path) -> tuple[date, str, list[dict[str, str | None]], list[str], int]:
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})", path.stem)
    if not match:
        raise ValueError("CSV filename must be exactly YYYY-MM-DD.csv")
    snapshot_date = date.fromisoformat(match.group(1))
    file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("CSV has no header row")
        original_headers = reader.fieldnames
        normalized = {header.strip().casefold(): header for header in original_headers if header}
        missing = REQUIRED_COLUMNS - set(normalized)
        if missing:
            raise ValueError(f"Missing required CSV columns: {', '.join(sorted(missing))}")
        rows: list[dict[str, str | None]] = []
        premium_tokens = 0
        for raw in reader:
            premium_tokens += sum(
                1 for value in raw.values()
                if value is not None and str(value).strip().casefold() == "[premium]"
            )
            row = {key.strip().casefold(): clean(value) for key, value in raw.items() if key}
            rows.append(row)
    return snapshot_date, file_hash, rows, original_headers, premium_tokens


def profile(rows: list[dict[str, str | None]], premium_tokens: int) -> dict[str, int]:
    ids = [r.get("listingid") for r in rows if r.get("listingid")]
    dom_values = [as_int(r.get("daysonmarket")) for r in rows]
    return {
        "rows": len(rows),
        "distinct_listing_ids": len(set(ids)),
        "duplicate_listing_id_rows": len(ids) - len(set(ids)),
        "missing_days_on_market": sum(v is None for v in dom_values),
        "premium_tokens": premium_tokens,
    }


def insert_date(cursor, snapshot_date: date) -> int:
    date_key = int(snapshot_date.strftime("%Y%m%d"))
    cursor.execute(
        """INSERT IGNORE INTO dim_date
           (date_key, full_date, calendar_year, calendar_quarter, month_number,
            month_name, day_of_month, day_of_week, day_name)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (date_key, snapshot_date, snapshot_date.year, (snapshot_date.month - 1) // 3 + 1,
         snapshot_date.month, snapshot_date.strftime("%B"), snapshot_date.day,
         snapshot_date.isoweekday(), snapshot_date.strftime("%A")),
    )
    return date_key


def dim_key(cursor, table: str, key_column: str, insert_sql: str,
            insert_values: tuple, select_sql: str, select_values: tuple) -> int | None:
    if all(value is None for value in select_values):
        return None
    cursor.execute(insert_sql, insert_values)
    cursor.execute(select_sql, select_values)
    result = cursor.fetchone()
    if result is None:
        raise RuntimeError(f"Could not resolve {table}.{key_column} after insert")
    return int(result[0])


def vehicle_key(cursor, row: dict[str, str | None], cache: dict[tuple, int]) -> int | None:
    attrs = [clean(row.get(k)) for k in (
        "year", "make", "model", "trim", "bodystyle", "fueltype", "drivetrain",
        "transmission", "engine", "vehiclecondition")]
    source_id = clean(row.get("carid"))
    if source_id is None and all(v is None for v in attrs):
        return None
    natural = source_id or f"profile:{digest(attrs)}"
    profile_hash = digest(attrs)
    cache_key = (natural, profile_hash)
    if cache_key in cache:
        return cache[cache_key]
    values = (natural, source_id, profile_hash, as_int(row.get("year")), *attrs[1:])
    sql = """INSERT IGNORE INTO dim_vehicle
      (vehicle_natural_key,source_car_id,vehicle_profile_hash,model_year,make,model,
       trim_name,body_style,fuel_type,drivetrain,transmission,engine,vehicle_condition)
      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
    cursor.execute(sql, values)
    cursor.execute("SELECT vehicle_key FROM dim_vehicle WHERE vehicle_natural_key=%s AND vehicle_profile_hash=%s", cache_key)
    cache[cache_key] = int(cursor.fetchone()[0])
    return cache[cache_key]


def dealer_key(cursor, row: dict[str, str | None], cache: dict[tuple, int]) -> int | None:
    seller_id = clean(row.get("sellerid"))
    attrs = [clean(row.get(k)) for k in (
        "sellername", "sellertype", "isfranchisedealer", "sellersalesstatus",
        "sellerrating", "sellerreviewcount")]
    if seller_id is None and all(v is None for v in attrs):
        return None
    profile_hash = digest(attrs)
    seller_id = seller_id or f"UNKNOWN:{profile_hash[:32]}"
    cache_key = (seller_id, profile_hash)
    if cache_key in cache:
        return cache[cache_key]
    values = (seller_id, profile_hash, attrs[0], attrs[1], as_bool(attrs[2]), attrs[3],
              as_decimal(attrs[4]), as_int(attrs[5]))
    cursor.execute("""INSERT IGNORE INTO dim_dealer
      (seller_id,dealer_profile_hash,seller_name,seller_type,is_franchise_dealer,
       seller_sales_status,seller_rating,seller_review_count)
      VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", values)
    cursor.execute("SELECT dealer_key FROM dim_dealer WHERE seller_id=%s AND dealer_profile_hash=%s", cache_key)
    cache[cache_key] = int(cursor.fetchone()[0])
    return cache[cache_key]


def location_key(cursor, row: dict[str, str | None], cache: dict[str, int]) -> int | None:
    attrs = [clean(row.get(k)) for k in (
        "sellercountry", "sellerstate", "sellercity", "sellerpostalcode",
        "sellerlatitude", "sellerlongitude")]
    if all(v is None for v in attrs):
        return None
    natural_key = digest(attrs)
    if natural_key in cache:
        return cache[natural_key]
    values = (natural_key, attrs[0], attrs[1], attrs[2], attrs[3], as_decimal(attrs[4], 6), as_decimal(attrs[5], 6))
    cursor.execute("""INSERT IGNORE INTO dim_location
      (location_natural_key,seller_country,seller_state,seller_city,seller_postal_code,
       seller_latitude,seller_longitude) VALUES (%s,%s,%s,%s,%s,%s,%s)""", values)
    cursor.execute("SELECT location_key FROM dim_location WHERE location_natural_key=%s", (natural_key,))
    cache[natural_key] = int(cursor.fetchone()[0])
    return cache[natural_key]


def load_file(path: Path, source_export: str, allow_date_revision: bool) -> int:
    snapshot_date, file_hash, rows, headers, premium_tokens = read_snapshot(path)
    stats = profile(rows, premium_tokens)
    print(f"File: {path.name} | rows: {stats['rows']} | columns: {len(headers)}")
    print(f"Distinct listing IDs: {stats['distinct_listing_ids']} | repeated-ID rows within file: {stats['duplicate_listing_id_rows']}")
    print(f"Missing daysOnMarket: {stats['missing_days_on_market']} | premium tokens in raw file: {stats['premium_tokens']}")
    if stats["rows"] < 900:
        print("FLAG: this is a smaller-than-usual daily file; it will still be loaded if you continue.")
    if stats["missing_days_on_market"]:
        print("FLAG: rows without daysOnMarket will have a NULL target.")

    import mysql.connector  # Imported only for a real database load; dry-run works without it.

    required_env = ["MYSQL_HOST", "MYSQL_USER", "MYSQL_PASSWORD"]
    missing_env = [name for name in required_env if name not in os.environ]
    if missing_env:
        raise RuntimeError(f"Set these environment variables before loading: {', '.join(missing_env)}")
    connection = mysql.connector.connect(
        host=os.environ["MYSQL_HOST"], port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.environ["MYSQL_USER"], password=os.environ["MYSQL_PASSWORD"],
        database=os.getenv("MYSQL_DATABASE", "cargurus_dw"), autocommit=False,
    )
    try:
        connection.start_transaction()
        cursor = connection.cursor()
        cursor.execute("SELECT source_file_id, load_status FROM etl_source_file WHERE file_sha256=%s", (file_hash,))
        existing = cursor.fetchone()
        if existing and existing[1] == "LOADED":
            connection.rollback()
            print("SKIP: this exact file hash is already loaded.")
            return 0
        if not allow_date_revision:
            cursor.execute("SELECT source_file_name FROM etl_source_file WHERE source_date=%s AND load_status='LOADED'", (snapshot_date,))
            prior = cursor.fetchone()
            if prior:
                raise RuntimeError(
                    f"A different file for {snapshot_date} is already loaded ({prior[0]}). "
                    "Choose one canonical file for each date, or review revisions before proceeding."
                )

        cursor.execute("""INSERT INTO etl_source_file
          (source_file_name,source_date,source_export_name,file_sha256,source_row_count,loaded_row_count,load_status)
          VALUES (%s,%s,%s,%s,%s,0,'PENDING')""",
          (path.name, snapshot_date, source_export, file_hash, len(rows)))
        source_file_id = int(cursor.lastrowid)
        date_key = insert_date(cursor, snapshot_date)
        vehicles: dict[tuple, int] = {}
        dealers: dict[tuple, int] = {}
        locations: dict[str, int] = {}
        fact_rows = []

        for row_number, row in enumerate(rows, start=1):
            dom = as_int(row.get("daysonmarket"))
            target = None if dom is None else int(dom > 30)
            fact_rows.append((
                date_key, source_file_id, row_number, clean(row.get("listingid")),
                vehicle_key(cursor, row, vehicles), dealer_key(cursor, row, dealers),
                location_key(cursor, row, locations), as_int(row.get("mileage")), dom,
                as_int(row.get("daysatdealer")), as_decimal(row.get("pricedifferential")),
                as_int(row.get("accidentcount")), as_int(row.get("ownercount")),
                as_bool(row.get("hasvehiclehistoryreport")), target,
            ))

        cursor.executemany("""INSERT INTO fact_listing_snapshot
          (snapshot_date_key,source_file_id,source_row_number,listing_id,vehicle_key,dealer_key,
           location_key,mileage,days_on_market,days_at_dealer,price_differential,accident_count,
           owner_count,has_vehicle_history_report,high_inventory_age)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", fact_rows)
        cursor.execute("""UPDATE etl_source_file SET loaded_row_count=%s,load_status='LOADED',
          loaded_at=CURRENT_TIMESTAMP,load_message='Loaded and reconciled by load_one_csv.py'
          WHERE source_file_id=%s""", (len(fact_rows), source_file_id))
        if len(fact_rows) != len(rows):
            raise RuntimeError("Source-to-fact row count reconciliation failed")
        connection.commit()
        print(f"SUCCESS: loaded and reconciled {len(fact_rows)} rows for {snapshot_date}.")
        return len(fact_rows)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, type=Path, help="One YYYY-MM-DD.csv snapshot")
    parser.add_argument("--source-export", default="manual", help="Short source-folder/export label")
    parser.add_argument("--dry-run", action="store_true", help="Profile the CSV without connecting to MySQL")
    parser.add_argument("--allow-date-revision", action="store_true", help="Allow another file for an already-loaded date; use only after comparing versions")
    args = parser.parse_args()
    try:
        if args.dry_run:
            snapshot_date, file_hash, rows, headers, premium_tokens = read_snapshot(args.file)
            stats = profile(rows, premium_tokens)
            print(f"File: {args.file.name} | date: {snapshot_date} | rows: {stats['rows']} | columns: {len(headers)}")
            print(f"SHA-256: {file_hash}")
            print(f"Distinct listing IDs: {stats['distinct_listing_ids']} | repeated-ID rows within file: {stats['duplicate_listing_id_rows']}")
            print(f"Missing daysOnMarket: {stats['missing_days_on_market']} | premium tokens: {stats['premium_tokens']}")
            if stats["rows"] < 900:
                print("FLAG: smaller-than-usual daily file; review it before loading.")
            if stats["missing_days_on_market"]:
                print("FLAG: missing daysOnMarket values will produce a NULL target.")
            print("DRY RUN: no MySQL connection or database changes were made.")
            return 0
        load_file(args.file, args.source_export, args.allow_date_revision)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
