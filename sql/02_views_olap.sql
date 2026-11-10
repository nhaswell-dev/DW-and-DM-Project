-- OLAP views over the cargurus_dw star schema (MySQL 8+). Applied after 01_schema.sql.
-- Every aggregate view carries the same measures:
--   n_listings, n_dealers (distinct seller_id), n_aged, share_aged (aged / non-NULL target),
--   avg_days_on_market.
-- Segment views also carry top_dealer_share: the largest single dealer's listings / n_listings.
-- The two WITH ROLLUP views omit top_dealer_share (a per-dealer CTE does not combine cleanly
-- with rollup subtotals); rollup_level = number of grouped-away columns (0 = finest, 3 = grand total).

CREATE OR REPLACE VIEW v_listing_flat AS
SELECT
  f.listing_key, f.listing_id, f.first_seen_date_key, d.full_date AS first_seen_date,
  d.calendar_year, d.month_number, d.month_name, d.iso_week, d.day_name,
  f.first_seen_at, f.last_seen_at, f.source_file_id,
  f.vehicle_key, v.model_year, v.make, v.model, v.trim_name, v.body_style, v.fuel_type,
  v.drivetrain, v.transmission, v.engine, v.vehicle_condition,
  CAST(YEAR(d.full_date) AS SIGNED) - CAST(v.model_year AS SIGNED) AS vehicle_age,
  CASE
    WHEN v.model_year IS NULL THEN NULL
    WHEN CAST(YEAR(d.full_date) AS SIGNED) - CAST(v.model_year AS SIGNED) <= 2 THEN '0-2'
    WHEN CAST(YEAR(d.full_date) AS SIGNED) - CAST(v.model_year AS SIGNED) <= 5 THEN '3-5'
    WHEN CAST(YEAR(d.full_date) AS SIGNED) - CAST(v.model_year AS SIGNED) <= 10 THEN '6-10'
    WHEN CAST(YEAR(d.full_date) AS SIGNED) - CAST(v.model_year AS SIGNED) <= 15 THEN '11-15'
    ELSE '16+'
  END AS age_band,
  f.dealer_key, dl.seller_id, dl.seller_name, dl.seller_type, dl.is_franchise_dealer,
  dl.seller_sales_status, dl.seller_rating, dl.seller_review_count,
  f.location_key, l.seller_country AS country, l.census_region, l.seller_state, l.seller_city,
  l.seller_postal_code, l.seller_latitude, l.seller_longitude,
  f.mileage,
  CASE
    WHEN f.mileage IS NULL THEN NULL
    WHEN f.mileage < 25000 THEN '0-25k'
    WHEN f.mileage < 50000 THEN '25-50k'
    WHEN f.mileage < 75000 THEN '50-75k'
    WHEN f.mileage < 100000 THEN '75-100k'
    WHEN f.mileage < 150000 THEN '100-150k'
    ELSE '150k+'
  END AS mileage_band,
  f.price_differential,
  -- CarGurus sign convention: price_differential = expected price - asking price, so a POSITIVE
  -- value means priced BELOW market (GREAT_PRICE averages +2,766; OVERPRICED averages -3,643).
  CASE
    WHEN f.price_differential IS NULL THEN NULL
    WHEN f.price_differential >= 2000 THEN 'below_market_2k+'
    WHEN f.price_differential > 0 THEN 'below_market_0-2k'
    WHEN f.price_differential > -2000 THEN 'above_market_0-2k'
    ELSE 'above_market_2k+'
  END AS price_diff_band,
  f.deal_rating_key, f.accident_count, f.owner_count, f.has_vehicle_history_report,
  f.images_count, f.options_count, f.days_on_market, f.days_at_dealer, f.high_inventory_age
FROM fact_listing f
JOIN dim_date d ON d.date_key = f.first_seen_date_key
LEFT JOIN dim_vehicle v ON v.vehicle_key = f.vehicle_key
LEFT JOIN dim_dealer dl ON dl.dealer_key = f.dealer_key
LEFT JOIN dim_location l ON l.location_key = f.location_key;

CREATE OR REPLACE VIEW v_aging_rollup_geo AS
SELECT
  country, census_region, seller_state,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT seller_id) AS n_dealers,
  CAST(COALESCE(SUM(high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(high_inventory_age = 1) / NULLIF(COUNT(high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  GROUPING(country) + GROUPING(census_region) + GROUPING(seller_state) AS rollup_level
FROM v_listing_flat
GROUP BY country, census_region, seller_state WITH ROLLUP;

CREATE OR REPLACE VIEW v_aging_drill_vehicle AS
SELECT
  make, model, trim_name,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT seller_id) AS n_dealers,
  CAST(COALESCE(SUM(high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(high_inventory_age = 1) / NULLIF(COUNT(high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  GROUPING(make) + GROUPING(model) + GROUPING(trim_name) AS rollup_level
FROM v_listing_flat
GROUP BY make, model, trim_name WITH ROLLUP;

CREATE OR REPLACE VIEW v_aging_by_segment AS
WITH dealer_counts AS (
  SELECT body_style, fuel_type, vehicle_condition, seller_id, COUNT(*) AS n
  FROM v_listing_flat WHERE seller_id IS NOT NULL
  GROUP BY body_style, fuel_type, vehicle_condition, seller_id
), top_dealer AS (
  SELECT body_style, fuel_type, vehicle_condition, MAX(n) AS top_n
  FROM dealer_counts GROUP BY body_style, fuel_type, vehicle_condition
)
SELECT
  f.body_style, f.fuel_type, f.vehicle_condition,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT f.seller_id) AS n_dealers,
  CAST(COALESCE(SUM(f.high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(f.high_inventory_age = 1) / NULLIF(COUNT(f.high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(f.days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  CAST(MAX(t.top_n) / COUNT(*) AS DECIMAL(6,4)) AS top_dealer_share
FROM v_listing_flat f
LEFT JOIN top_dealer t
  ON t.body_style <=> f.body_style AND t.fuel_type <=> f.fuel_type AND t.vehicle_condition <=> f.vehicle_condition
GROUP BY f.body_style, f.fuel_type, f.vehicle_condition;

CREATE OR REPLACE VIEW v_slice_electric_by_state AS
WITH electric AS (
  SELECT * FROM v_listing_flat WHERE fuel_type = 'Electric'
), dealer_counts AS (
  SELECT seller_state, seller_id, COUNT(*) AS n
  FROM electric WHERE seller_id IS NOT NULL GROUP BY seller_state, seller_id
), top_dealer AS (
  SELECT seller_state, MAX(n) AS top_n FROM dealer_counts GROUP BY seller_state
)
SELECT
  f.seller_state,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT f.seller_id) AS n_dealers,
  CAST(COALESCE(SUM(f.high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(f.high_inventory_age = 1) / NULLIF(COUNT(f.high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(f.days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  CAST(MAX(t.top_n) / COUNT(*) AS DECIMAL(6,4)) AS top_dealer_share
FROM electric f
LEFT JOIN top_dealer t ON t.seller_state <=> f.seller_state
GROUP BY f.seller_state;

CREATE OR REPLACE VIEW v_slice_cpo_by_make AS
WITH cpo AS (
  SELECT * FROM v_listing_flat WHERE vehicle_condition = 'CPO'
), dealer_counts AS (
  SELECT make, seller_id, COUNT(*) AS n
  FROM cpo WHERE seller_id IS NOT NULL GROUP BY make, seller_id
), top_dealer AS (
  SELECT make, MAX(n) AS top_n FROM dealer_counts GROUP BY make
)
SELECT
  f.make,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT f.seller_id) AS n_dealers,
  CAST(COALESCE(SUM(f.high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(f.high_inventory_age = 1) / NULLIF(COUNT(f.high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(f.days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  CAST(MAX(t.top_n) / COUNT(*) AS DECIMAL(6,4)) AS top_dealer_share
FROM cpo f
LEFT JOIN top_dealer t ON t.make <=> f.make
GROUP BY f.make;

CREATE OR REPLACE VIEW v_dice_body_mileage_region AS
WITH dealer_counts AS (
  SELECT body_style, mileage_band, census_region, seller_id, COUNT(*) AS n
  FROM v_listing_flat WHERE seller_id IS NOT NULL
  GROUP BY body_style, mileage_band, census_region, seller_id
), top_dealer AS (
  SELECT body_style, mileage_band, census_region, MAX(n) AS top_n
  FROM dealer_counts GROUP BY body_style, mileage_band, census_region
)
SELECT
  f.body_style, f.mileage_band, f.census_region,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT f.seller_id) AS n_dealers,
  CAST(COALESCE(SUM(f.high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(f.high_inventory_age = 1) / NULLIF(COUNT(f.high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(f.days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  CAST(MAX(t.top_n) / COUNT(*) AS DECIMAL(6,4)) AS top_dealer_share
FROM v_listing_flat f
LEFT JOIN top_dealer t
  ON t.body_style <=> f.body_style AND t.mileage_band <=> f.mileage_band AND t.census_region <=> f.census_region
GROUP BY f.body_style, f.mileage_band, f.census_region;

CREATE OR REPLACE VIEW v_aging_by_price_position AS
WITH dealer_counts AS (
  SELECT deal_rating_key, price_diff_band, seller_id, COUNT(*) AS n
  FROM v_listing_flat WHERE seller_id IS NOT NULL
  GROUP BY deal_rating_key, price_diff_band, seller_id
), top_dealer AS (
  SELECT deal_rating_key, price_diff_band, MAX(n) AS top_n
  FROM dealer_counts GROUP BY deal_rating_key, price_diff_band
)
SELECT
  f.deal_rating_key, f.price_diff_band,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT f.seller_id) AS n_dealers,
  CAST(COALESCE(SUM(f.high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(f.high_inventory_age = 1) / NULLIF(COUNT(f.high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(f.days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  CAST(MAX(t.top_n) / COUNT(*) AS DECIMAL(6,4)) AS top_dealer_share
FROM v_listing_flat f
LEFT JOIN top_dealer t ON t.deal_rating_key <=> f.deal_rating_key AND t.price_diff_band <=> f.price_diff_band
GROUP BY f.deal_rating_key, f.price_diff_band;

CREATE OR REPLACE VIEW v_slow_dealers AS
SELECT
  seller_id, MAX(seller_type) AS seller_type, MAX(seller_state) AS seller_state,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT seller_id) AS n_dealers,
  CAST(COALESCE(SUM(high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(high_inventory_age = 1) / NULLIF(COUNT(high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  RANK() OVER (ORDER BY SUM(high_inventory_age = 1) / NULLIF(COUNT(high_inventory_age), 0) DESC,
               COUNT(*) DESC) AS aged_rank
FROM v_listing_flat
WHERE seller_id IS NOT NULL
GROUP BY seller_id
HAVING COUNT(*) >= 20;

CREATE OR REPLACE VIEW v_cohort_drift AS
SELECT
  first_seen_date,
  COUNT(*) AS n_listings,
  COUNT(DISTINCT seller_id) AS n_dealers,
  CAST(COALESCE(SUM(high_inventory_age = 1), 0) AS UNSIGNED) AS n_aged,
  CAST(SUM(high_inventory_age = 1) / NULLIF(COUNT(high_inventory_age), 0) AS DECIMAL(6,4)) AS share_aged,
  CAST(AVG(days_on_market) AS DECIMAL(8,2)) AS avg_days_on_market,
  CAST(AVG(TIMESTAMPDIFF(HOUR, first_seen_at, last_seen_at)) / 24 AS DECIMAL(8,2)) AS avg_observed_days
FROM v_listing_flat
GROUP BY first_seen_date;
