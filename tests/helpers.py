"""Shared test utilities: synthetic CSV writer and a query shortcut."""

from __future__ import annotations

import csv
from contextlib import closing
from pathlib import Path

# The 64 source columns, in the order the Rebrowser daily CSVs use.
HEADER = [
    "_primaryKey", "_firstSeenAt", "_lastSeenAt", "listingId", "vin", "price", "expectedPrice",
    "priceDifferential", "dealScore", "dealRatingKey", "mileage", "vehicleCondition", "stockNumber",
    "year", "make", "model", "trim", "bodyStyle", "exteriorColor", "interiorColor", "transmission",
    "drivetrain", "engine", "fuelType", "fuelTankCapacity", "mpgCity", "mpgHighway", "mpgCombined",
    "numberOfDoors", "description", "options", "images", "imagesCount", "daysAtDealer", "daysOnMarket",
    "accidentCount", "ownerCount", "hasVehicleHistoryReport", "optionsCount", "highLeverage",
    "isNationwideShipper", "entityId", "carId", "makeId", "modelId", "postalCode", "sellerId",
    "sellerType", "sellerName", "sellerStreet", "sellerCity", "sellerState", "sellerPostalCode",
    "sellerCountry", "sellerLatitude", "sellerLongitude", "sellerPhone", "sellerPhoneSMS",
    "sellerWebsite", "isFranchiseDealer", "sellerSalesStatus", "sellerRating", "sellerReviewCount",
    "listingUrl",
]


def write_csv(path: Path, rows: list[dict[str, str]]) -> Path:
    """Write rows with the full source header; unspecified columns are empty strings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADER, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in HEADER})
    return path


def write_manifest(directory: Path, rows: list) -> Path:
    """Write MANIFEST.csv (MANIFEST_FIELDS columns) for a list of ManifestRow."""
    from dataclasses import asdict

    from etl.materialize import MANIFEST_FIELDS, MANIFEST_NAME

    path = directory / MANIFEST_NAME
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(asdict(row) for row in rows)
    return path


def cols(conn, table: str) -> list[str]:
    """Column names of a table or view in the connection's current database, in order."""
    return [r[0] for r in q(conn, "SELECT column_name FROM information_schema.columns "
                                  "WHERE table_schema=DATABASE() AND table_name=%s ORDER BY ordinal_position",
                            (table,))]


def q(conn, sql: str, params: tuple = ()) -> list[tuple]:
    """Execute sql and return every row."""
    with closing(conn.cursor()) as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()
