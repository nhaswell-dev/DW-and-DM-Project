-- Proposed MySQL 8.0 schema for the CarGurus inventory-aging project.
-- Grain: one row per source listing observation in one dated CSV snapshot.
-- This is a review draft. Confirm table/field types against the current CSV headers
-- and run the duplicate-ID checks before using listing_id as a business key.

CREATE DATABASE IF NOT EXISTS cargurus_dw
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE cargurus_dw;

CREATE TABLE IF NOT EXISTS etl_source_file (
  source_file_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  source_file_name VARCHAR(255) NOT NULL,
  source_date DATE NOT NULL,
  source_export_name VARCHAR(150) NOT NULL,
  file_sha256 CHAR(64) NOT NULL,
  source_row_count INT UNSIGNED NOT NULL,
  loaded_row_count INT UNSIGNED NOT NULL DEFAULT 0,
  load_status ENUM('PENDING','LOADED','REJECTED') NOT NULL DEFAULT 'PENDING',
  loaded_at TIMESTAMP NULL,
  load_message VARCHAR(1000) NULL,
  PRIMARY KEY (source_file_id),
  UNIQUE KEY uq_source_file_hash (file_sha256),
  KEY ix_source_date (source_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_date (
  date_key INT UNSIGNED NOT NULL,
  full_date DATE NOT NULL,
  calendar_year SMALLINT UNSIGNED NOT NULL,
  calendar_quarter TINYINT UNSIGNED NOT NULL,
  month_number TINYINT UNSIGNED NOT NULL,
  month_name VARCHAR(12) NOT NULL,
  day_of_month TINYINT UNSIGNED NOT NULL,
  day_of_week TINYINT UNSIGNED NOT NULL,
  day_name VARCHAR(12) NOT NULL,
  PRIMARY KEY (date_key),
  UNIQUE KEY uq_dim_date_full_date (full_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_vehicle (
  vehicle_key BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  vehicle_natural_key VARCHAR(128) NOT NULL,
  source_car_id VARCHAR(128) NULL,
  vehicle_profile_hash CHAR(64) NOT NULL,
  model_year SMALLINT UNSIGNED NULL,
  make VARCHAR(100) NULL,
  model VARCHAR(150) NULL,
  trim_name VARCHAR(200) NULL,
  body_style VARCHAR(100) NULL,
  fuel_type VARCHAR(80) NULL,
  drivetrain VARCHAR(80) NULL,
  transmission VARCHAR(100) NULL,
  engine VARCHAR(200) NULL,
  vehicle_condition VARCHAR(80) NULL,
  PRIMARY KEY (vehicle_key),
  UNIQUE KEY uq_vehicle_version (vehicle_natural_key, vehicle_profile_hash),
  KEY ix_vehicle_make_model_year (make, model, model_year)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_dealer (
  dealer_key BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  seller_id VARCHAR(128) NOT NULL,
  dealer_profile_hash CHAR(64) NOT NULL,
  seller_name VARCHAR(255) NULL,
  seller_type VARCHAR(80) NULL,
  is_franchise_dealer TINYINT NULL,
  seller_sales_status VARCHAR(100) NULL,
  seller_rating DECIMAL(5,2) NULL,
  seller_review_count INT UNSIGNED NULL,
  PRIMARY KEY (dealer_key),
  UNIQUE KEY uq_dealer_version (seller_id, dealer_profile_hash),
  KEY ix_dealer_type (seller_type)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_location (
  location_key BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  location_natural_key CHAR(64) NOT NULL,
  seller_country CHAR(2) NULL,
  seller_state VARCHAR(80) NULL,
  seller_city VARCHAR(120) NULL,
  seller_postal_code VARCHAR(20) NULL,
  seller_latitude DECIMAL(9,6) NULL,
  seller_longitude DECIMAL(9,6) NULL,
  PRIMARY KEY (location_key),
  UNIQUE KEY uq_location_natural_key (location_natural_key),
  KEY ix_location_state_city (seller_state, seller_city),
  KEY ix_location_postal (seller_postal_code)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS fact_listing_snapshot (
  listing_snapshot_key BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  snapshot_date_key INT UNSIGNED NOT NULL,
  source_file_id BIGINT UNSIGNED NOT NULL,
  source_row_number INT UNSIGNED NOT NULL,
  listing_id VARCHAR(128) NULL,
  vehicle_key BIGINT UNSIGNED NULL,
  dealer_key BIGINT UNSIGNED NULL,
  location_key BIGINT UNSIGNED NULL,
  mileage INT UNSIGNED NULL,
  days_on_market INT UNSIGNED NULL,
  days_at_dealer INT UNSIGNED NULL,
  price_differential DECIMAL(12,2) NULL,
  accident_count TINYINT UNSIGNED NULL,
  owner_count TINYINT UNSIGNED NULL,
  has_vehicle_history_report TINYINT NULL,
  high_inventory_age TINYINT NULL,
  source_duplicate_flag TINYINT NOT NULL DEFAULT 0,
  PRIMARY KEY (listing_snapshot_key),
  UNIQUE KEY uq_source_row (source_file_id, source_row_number),
  KEY ix_snapshot_age (snapshot_date_key, high_inventory_age),
  KEY ix_listing_snapshot (listing_id, snapshot_date_key),
  KEY ix_vehicle_snapshot (vehicle_key, snapshot_date_key),
  KEY ix_dealer_snapshot (dealer_key, snapshot_date_key),
  CONSTRAINT fk_fact_date FOREIGN KEY (snapshot_date_key) REFERENCES dim_date(date_key),
  CONSTRAINT fk_fact_source_file FOREIGN KEY (source_file_id) REFERENCES etl_source_file(source_file_id),
  CONSTRAINT fk_fact_vehicle FOREIGN KEY (vehicle_key) REFERENCES dim_vehicle(vehicle_key),
  CONSTRAINT fk_fact_dealer FOREIGN KEY (dealer_key) REFERENCES dim_dealer(dealer_key),
  CONSTRAINT fk_fact_location FOREIGN KEY (location_key) REFERENCES dim_location(location_key)
) ENGINE=InnoDB;

-- ETL rule for high_inventory_age:
--   NULL when days_on_market is NULL
--   1 when days_on_market > 30
--   0 when days_on_market <= 30
-- Keep days_on_market out of model predictors because it defines the target.
--
-- Intentionally excluded from the warehouse fact/model inputs:
-- price, expectedPrice, dealScore, and vin are masked as [PREMIUM] in the free sample.
-- Never convert the [PREMIUM] placeholder to numeric zero.
-- listing_id is retained for traceability, not as a predictive feature.

-- Before relying on listing_id for cross-date tracking, validate repeats:
-- SELECT listing_id, COUNT(DISTINCT snapshot_date_key) AS observed_dates
-- FROM fact_listing_snapshot
-- WHERE listing_id IS NOT NULL
-- GROUP BY listing_id
-- HAVING COUNT(DISTINCT snapshot_date_key) > 1;

-- Same-date duplicate audit:
-- SELECT snapshot_date_key, listing_id, COUNT(*) AS row_count
-- FROM fact_listing_snapshot
-- WHERE listing_id IS NOT NULL
-- GROUP BY snapshot_date_key, listing_id
-- HAVING COUNT(*) > 1;
