-- cargurus_dw star schema (MySQL 8+). Applied to the connection's current database:
-- no CREATE DATABASE / USE here, so the same file builds cargurus_dw and cargurus_dw_test.
-- Grain of fact_listing: one row per listing, taken from the first daily file it appears in
-- (first-seen cohort). Masked [PREMIUM] fields (price, expectedPrice, dealScore, vin) are not loaded.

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
  iso_week TINYINT UNSIGNED NOT NULL,
  day_of_month TINYINT UNSIGNED NOT NULL,
  day_of_week TINYINT UNSIGNED NOT NULL,
  day_name VARCHAR(12) NOT NULL,
  PRIMARY KEY (date_key),
  UNIQUE KEY uq_dim_date_full_date (full_date)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dim_vehicle (
  vehicle_key BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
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
  UNIQUE KEY uq_vehicle_profile (vehicle_profile_hash),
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
  census_region VARCHAR(10) NULL,
  seller_city VARCHAR(120) NULL,
  seller_postal_code VARCHAR(20) NULL,
  seller_latitude DECIMAL(9,6) NULL,
  seller_longitude DECIMAL(9,6) NULL,
  PRIMARY KEY (location_key),
  UNIQUE KEY uq_location_natural_key (location_natural_key),
  KEY ix_location_region_state (census_region, seller_state),
  KEY ix_location_state_city (seller_state, seller_city),
  KEY ix_location_postal (seller_postal_code)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS fact_listing (
  listing_key BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  first_seen_date_key INT UNSIGNED NOT NULL,
  source_file_id BIGINT UNSIGNED NOT NULL,
  source_row_number INT UNSIGNED NOT NULL,
  listing_id VARCHAR(32) NOT NULL,
  vehicle_key BIGINT UNSIGNED NULL,
  dealer_key BIGINT UNSIGNED NULL,
  location_key BIGINT UNSIGNED NULL,
  first_seen_at DATETIME(3) NULL,
  last_seen_at DATETIME(3) NULL,
  mileage INT UNSIGNED NULL,
  days_on_market INT UNSIGNED NULL,
  days_at_dealer INT UNSIGNED NULL,
  price_differential DECIMAL(12,2) NULL,
  deal_rating_key VARCHAR(20) NULL,
  accident_count TINYINT UNSIGNED NULL,
  owner_count TINYINT UNSIGNED NULL,
  has_vehicle_history_report TINYINT NULL,
  images_count SMALLINT UNSIGNED NULL,
  options_count SMALLINT UNSIGNED NULL,
  high_inventory_age TINYINT NULL,
  PRIMARY KEY (listing_key),
  UNIQUE KEY uq_fact_listing_id (listing_id),
  UNIQUE KEY uq_fact_source_row (source_file_id, source_row_number),
  KEY ix_fact_date_age (first_seen_date_key, high_inventory_age),
  KEY ix_fact_vehicle (vehicle_key),
  KEY ix_fact_dealer (dealer_key),
  KEY ix_fact_location (location_key),
  CONSTRAINT fk_fact_date FOREIGN KEY (first_seen_date_key) REFERENCES dim_date(date_key),
  CONSTRAINT fk_fact_source_file FOREIGN KEY (source_file_id) REFERENCES etl_source_file(source_file_id),
  CONSTRAINT fk_fact_vehicle FOREIGN KEY (vehicle_key) REFERENCES dim_vehicle(vehicle_key),
  CONSTRAINT fk_fact_dealer FOREIGN KEY (dealer_key) REFERENCES dim_dealer(dealer_key),
  CONSTRAINT fk_fact_location FOREIGN KEY (location_key) REFERENCES dim_location(location_key)
) ENGINE=InnoDB;

-- high_inventory_age (the classification target):
--   NULL when days_on_market is NULL, 1 when days_on_market > 30, otherwise 0.
-- days_on_market and days_at_dealer define or leak the target: never use them as model features.
