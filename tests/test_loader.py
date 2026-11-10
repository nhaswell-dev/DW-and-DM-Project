from datetime import datetime
from decimal import Decimal

import pytest

from etl.loader import DateAlreadyLoadedError, load_file
from tests.helpers import q, write_csv

CONFIG_A = {"year": "2019", "make": "Honda", "model": "Civic", "trim": "EX", "bodyStyle": "Sedan",
            "fuelType": "Gasoline", "drivetrain": "FWD", "transmission": "Automatic", "engine": "2.0L I4",
            "vehicleCondition": "Used"}
DEALER_A = {"sellerType": "DEALER", "sellerName": "Peach Motors", "isFranchiseDealer": "true",
            "sellerSalesStatus": "ACTIVE", "sellerRating": "4.5", "sellerReviewCount": "120"}
ATLANTA = {"sellerCountry": "US", "sellerState": "GA", "sellerCity": "Atlanta", "sellerPostalCode": "30303",
           "sellerLatitude": "33.7490", "sellerLongitude": "-84.3880"}
SEEN = {"_firstSeenAt": "2026-01-05 09:15:00.123", "_lastSeenAt": "2026-01-20 18:00:00.000"}


def row(listing_id: str, **overrides: str) -> dict[str, str]:
    base = {"listingId": listing_id, "daysOnMarket": "5", "sellerId": "362744", "mileage": "42000",
            **CONFIG_A, **DEALER_A, **ATLANTA, **SEEN}
    return {**base, **overrides}


@pytest.fixture
def synthetic_csv(tmp_path):
    return write_csv(tmp_path / "2026-01-05.csv", [
        row("L1", daysOnMarket="31"),
        row("L2", daysOnMarket="30", sellerId="362744.0"),
        row("L3", daysOnMarket=""),
        row("L4", price="[PREMIUM]", priceDifferential="-3030", make="Ford", model="F-150"),
        row("L5", sellerId="555", isFranchiseDealer=""),
        row("L6", _firstSeenAt="2026-01-05 12:00:00.000", _lastSeenAt="2026-01-05 08:00:00.000"),
    ])


def test_load_maps_rows(test_conn, synthetic_csv):
    assert load_file(test_conn, synthetic_csv, "synthetic").status == "LOADED"
    assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(6,)]
    assert q(test_conn, "SELECT listing_id, high_inventory_age FROM fact_listing WHERE listing_id IN ('L1','L2','L3') "
             "ORDER BY listing_id") == [("L1", 1), ("L2", 0), ("L3", None)]
    assert q(test_conn, "SELECT price_differential FROM fact_listing WHERE listing_id='L4'") == [(Decimal("-3030.00"),)]
    assert q(test_conn, "SELECT COUNT(*) FROM dim_dealer WHERE seller_id='362744'") == [(1,)]
    assert q(test_conn, "SELECT COUNT(DISTINCT vehicle_key) FROM fact_listing WHERE listing_id IN ('L1','L2')") == [(1,)]
    assert q(test_conn, "SELECT d.is_franchise_dealer FROM fact_listing f JOIN dim_dealer d USING (dealer_key) "
             "WHERE f.listing_id='L5'") == [(None,)]
    assert q(test_conn, "SELECT census_region FROM dim_location WHERE seller_state='GA'") == [("South",)]


def test_timestamps_and_inverted_seen_order_load_unchanged(test_conn, synthetic_csv):
    load_file(test_conn, synthetic_csv, "synthetic")
    assert q(test_conn, "SELECT first_seen_at, last_seen_at, first_seen_date_key FROM fact_listing "
             "WHERE listing_id IN ('L1','L6') ORDER BY listing_id") == [
        (datetime(2026, 1, 5, 9, 15, 0, 123000), datetime(2026, 1, 20, 18, 0), 20260105),
        (datetime(2026, 1, 5, 12, 0), datetime(2026, 1, 5, 8, 0), 20260105)]
    assert q(test_conn, "SELECT iso_week, day_name FROM dim_date WHERE date_key=20260105") == [(2, "Monday")]


def test_same_file_twice_is_skipped(test_conn, synthetic_csv):
    load_file(test_conn, synthetic_csv, "s")
    assert load_file(test_conn, synthetic_csv, "s").status == "SKIPPED"
    assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(6,)]


def test_different_file_same_date_is_rejected(test_conn, synthetic_csv, tmp_path):
    load_file(test_conn, synthetic_csv, "s")
    other = write_csv(tmp_path / "other" / "2026-01-05.csv", [{"listingId": "L9", "daysOnMarket": "1",
                       "_firstSeenAt": "2026-01-05 10:00:00.000"}])
    with pytest.raises(DateAlreadyLoadedError):
        load_file(test_conn, other, "s")
    assert q(test_conn, "SELECT COUNT(*) FROM fact_listing WHERE listing_id='L9'") == [(0,)]


def test_duplicate_listing_id_rolls_back_whole_file(test_conn, tmp_path):
    dup = write_csv(tmp_path / "2026-01-06.csv", [{"listingId": "D1", "daysOnMarket": "1",
            "_firstSeenAt": "2026-01-06 10:00:00.000"}] * 2)
    with pytest.raises(Exception):
        load_file(test_conn, dup, "s")
    assert q(test_conn, "SELECT COUNT(*) FROM fact_listing") == [(0,)]
    assert q(test_conn, "SELECT COUNT(*) FROM etl_source_file WHERE load_status='LOADED'") == [(0,)]


@pytest.mark.integration
def test_real_file_loads_1000_rows(test_conn, real_raw_dir):
    assert load_file(test_conn, real_raw_dir / "2026-08-11.csv", "real").rows == 1000
