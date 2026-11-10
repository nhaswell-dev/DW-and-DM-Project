from etl.db import REPO_ROOT, run_sql_file


def cols(conn, table):
    cur = conn.cursor()
    cur.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s "
        "ORDER BY ordinal_position", (table,))
    return [r[0] for r in cur.fetchall()]


def test_fact_listing_columns(test_conn):
    assert cols(test_conn, "fact_listing") == ["listing_key", "first_seen_date_key", "source_file_id", "source_row_number",
        "listing_id", "vehicle_key", "dealer_key", "location_key", "first_seen_at", "last_seen_at", "mileage",
        "days_on_market", "days_at_dealer", "price_differential", "deal_rating_key", "accident_count", "owner_count",
        "has_vehicle_history_report", "images_count", "options_count", "high_inventory_age"]


def test_dimension_changes(test_conn):
    assert "source_car_id" not in cols(test_conn, "dim_vehicle")
    assert "census_region" in cols(test_conn, "dim_location")
    assert "iso_week" in cols(test_conn, "dim_date")


def test_fact_constraints(test_conn):
    cur = test_conn.cursor()
    cur.execute("SELECT COUNT(*) FROM information_schema.referential_constraints "
                "WHERE constraint_schema=DATABASE() AND table_name='fact_listing'")
    assert cur.fetchone()[0] == 5
    cur.execute("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema=DATABASE() "
                "AND table_name='fact_listing' AND index_name<>'PRIMARY' AND non_unique=0 AND column_name='listing_id'")
    assert cur.fetchone()[0] == 1


def test_schema_is_rerunnable(test_conn):
    run_sql_file(test_conn, REPO_ROOT / "sql/01_schema.sql")   # second application must not error
