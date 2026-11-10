import pytest

from etl.batch import run_batch
from etl.db import REPO_ROOT, run_sql_file
from etl.reconcile import sql_files
from tests.helpers import cols, q

MODEL_COLUMNS = [
    "listing_id", "seller_id", "first_seen_date", "high_inventory_age",
    "vehicle_age", "mileage", "accident_count", "owner_count", "seller_rating", "seller_review_count",
    "price_differential", "images_count", "options_count",
    "make", "body_style", "fuel_type", "drivetrain", "transmission", "vehicle_condition",
    "has_vehicle_history_report", "seller_type", "is_franchise_dealer", "seller_state", "deal_rating_key",
]


@pytest.fixture
def model_view(test_conn, two_file_raw):
    """two_file_raw loaded, with the OLAP and model views applied."""
    run_batch(test_conn, two_file_raw)
    for name in ("02_views_olap.sql", "03_view_model.sql"):
        run_sql_file(test_conn, REPO_ROOT / "sql" / name)
    return test_conn


def test_model_view_columns(test_conn, model_view):
    assert cols(test_conn, "v_model_dataset") == MODEL_COLUMNS


def test_model_view_has_no_leaky_columns(test_conn, model_view):
    leaky = {"days_on_market", "days_at_dealer", "first_seen_at", "last_seen_at", "listing_key"}
    assert not leaky & set(cols(test_conn, "v_model_dataset"))


def test_model_view_one_row_per_fact(test_conn, model_view):
    assert q(test_conn, "SELECT COUNT(*) FROM v_model_dataset") == q(test_conn, "SELECT COUNT(*) FROM fact_listing")


def test_sql_files_in_order():
    assert [p.name for p in sql_files()] == ["01_schema.sql", "02_views_olap.sql", "03_view_model.sql"]
