-- v_model_dataset: the only input the classifiers read (spec section 8).
-- One row per listing, including rows with a NULL target (dropped and counted in pandas).
-- Columns that define or leak the target are left out on purpose:
--   days_on_market, days_at_dealer, first_seen_at, last_seen_at, and every surrogate key.
-- listing_id is kept for traceability, seller_id for the dealer-grouped split, and
-- first_seen_date for the date split. None of the three is a model feature.

CREATE OR REPLACE VIEW v_model_dataset AS
SELECT
  listing_id, seller_id, first_seen_date, high_inventory_age,
  vehicle_age, mileage, accident_count, owner_count, seller_rating, seller_review_count,
  price_differential, images_count, options_count,
  make, body_style, fuel_type, drivetrain, transmission, vehicle_condition,
  has_vehicle_history_report, seller_type, is_franchise_dealer, seller_state, deal_rating_key
FROM v_listing_flat;
