from datetime import date
from decimal import Decimal

import pytest

from etl.batch import run_batch
from etl.db import REPO_ROOT, run_sql_file
from etl.materialize import materialize
from tests.helpers import q, write_csv

VIEW_NAMES = ["v_listing_flat", "v_aging_rollup_geo", "v_aging_drill_vehicle", "v_aging_by_segment",
              "v_slice_electric_by_state", "v_slice_cpo_by_make", "v_dice_body_mileage_region",
              "v_aging_by_price_position", "v_slow_dealers", "v_cohort_drift"]
SEGMENT = {"bodyStyle": "SUV", "fuelType": "Electric", "vehicleCondition": "CPO", "make": "Tesla",
           "model": "Model Y", "trim": "Long Range", "year": "2022", "sellerCountry": "US"}


def listing(listing_id: str, day: str, seller: str, state: str, dom: int, **extra: str) -> dict[str, str]:
    return {"listingId": listing_id, "daysOnMarket": str(dom), "_firstSeenAt": f"{day} 08:00:00.000",
            "_lastSeenAt": f"{day} 20:00:00.000", "sellerId": seller, "sellerState": state,
            "sellerCity": "Austin" if state == "TX" else "Albany", "mileage": "60000",
            "priceDifferential": "500", "dealRatingKey": "GOOD_PRICE", **SEGMENT, **extra}


@pytest.fixture
def view_data(test_conn, tmp_path):
    """Dealer A: 21 listings (7 aged) in TX; dealer B: 3 listings in NY; two first-seen dates."""
    overrides = {"A1": {"mileage": "24999"}, "A2": {"mileage": "25000"}, "A3": {"mileage": "150000"},
                 "A4": {"priceDifferential": "2000", "dealRatingKey": "GREAT_PRICE"},
                 "A5": {"priceDifferential": "0", "dealRatingKey": "FAIR_PRICE"},
                 "A6": {"priceDifferential": "-1999", "dealRatingKey": "POOR_PRICE"},
                 "A7": {"priceDifferential": "-2000", "dealRatingKey": "OVERPRICED"}}
    a_rows = [listing(f"A{i}", "2026-02-01" if i <= 12 else "2026-02-02", "A", "TX", 45 if i <= 7 else 5,
                      **overrides.get(f"A{i}", {}))
              for i in range(1, 22)]
    b_rows = [listing(f"B{i}", "2026-02-02", "B", "NY", 3, **({"year": "2027"} if i == 3 else {}))
              for i in range(1, 4)]
    data = tmp_path / "src" / "carguruscom-dataset-main" / "car-listings" / "data"
    write_csv(data / "2026-02-01.csv", [r for r in a_rows if r["_firstSeenAt"].startswith("2026-02-01")])
    write_csv(data / "2026-02-02.csv", [r for r in a_rows if r["_firstSeenAt"].startswith("2026-02-02")] + b_rows)
    raw = tmp_path / "raw"
    materialize(tmp_path / "src", raw, base_delay_s=0)
    run_batch(test_conn, raw)
    run_sql_file(test_conn, REPO_ROOT / "sql" / "02_views_olap.sql")
    return test_conn


def test_rollup_grand_total_matches_fact(test_conn, view_data):
    assert q(test_conn, "SELECT n_listings, n_aged FROM v_aging_rollup_geo WHERE rollup_level = 3") == [(24, 7)]


def test_rollup_state_rows_carry_region(test_conn, view_data):
    assert q(test_conn, "SELECT census_region, seller_state, n_listings FROM v_aging_rollup_geo "
             "WHERE rollup_level = 0 ORDER BY seller_state") == [("Northeast", "NY", 3), ("South", "TX", 21)]


def test_mileage_band_boundaries(test_conn, view_data):
    got = dict(q(test_conn, "SELECT mileage, mileage_band FROM v_listing_flat WHERE mileage IN (24999,25000,150000)"))
    assert got == {24999: "0-25k", 25000: "25-50k", 150000: "150k+"}


def test_price_diff_band_follows_cargurus_sign(test_conn, view_data):
    # In CarGurus data a POSITIVE priceDifferential means priced BELOW market (GREAT_PRICE is positive).
    got = dict(q(test_conn, "SELECT listing_id, price_diff_band FROM v_listing_flat "
                            "WHERE listing_id IN ('A4','A5','A6','A7','A8')"))
    assert got == {"A4": "below_market_2k+", "A8": "below_market_0-2k", "A5": "above_market_0-2k",
                   "A6": "above_market_0-2k", "A7": "above_market_2k+"}


def test_vehicle_age_handles_next_model_year(test_conn, view_data):
    assert q(test_conn, "SELECT listing_id, vehicle_age FROM v_listing_flat WHERE listing_id IN ('A1','B3') "
             "ORDER BY listing_id") == [("A1", 4), ("B3", -1)]


def test_age_band(test_conn, view_data):   # A1 is a 2022 car seen in 2026; B3 is a 2027 model
    assert dict(q(test_conn, "SELECT listing_id, age_band FROM v_listing_flat WHERE listing_id IN ('A1','B3')")) == {
        "A1": "3-5", "B3": "0-2"}


def test_slow_dealers_ranked(test_conn, view_data):
    assert q(test_conn, "SELECT seller_id, aged_rank FROM v_slow_dealers") == [("A", 1)]


def test_top_dealer_share(test_conn, view_data):   # all 24 listings share one body/fuel/condition segment
    assert q(test_conn, "SELECT n_dealers, top_dealer_share FROM v_aging_by_segment") == [(2, Decimal("0.8750"))]


def test_slow_dealers_threshold(test_conn, view_data):
    assert q(test_conn, "SELECT seller_id, n_listings, share_aged FROM v_slow_dealers") == [("A", 21, Decimal("0.3333"))]


def test_cohort_drift_one_row_per_date(test_conn, view_data):
    assert q(test_conn, "SELECT first_seen_date, n_listings, avg_observed_days FROM v_cohort_drift "
             "ORDER BY first_seen_date") == [
        (date(2026, 2, 1), 12, Decimal("0.50")),
        (date(2026, 2, 2), 12, Decimal("0.50"))]


def test_every_view_selects(test_conn, view_data):
    for v in VIEW_NAMES:
        q(test_conn, f"SELECT * FROM {v} LIMIT 1")
