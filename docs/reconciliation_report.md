# Reconciliation report

Run at 2026-11-10T15:34:13.

| Check | Result | Blocking | Detail |
|---|---|---|---|
| manifest_complete | PASS | yes | 71 files, 2026-08-11 to 2026-10-20, no gaps |
| files_loaded | PASS | yes | all 71 manifest files LOADED |
| row_counts_match | PASS | yes | all 71 files match |
| fact_total | PASS | yes | 66,103 fact rows; manifest 66,103 rows across 71 files |
| no_duplicate_listing_ids | PASS | yes | 0 repeated listing_id values |
| no_orphan_fks | PASS | yes | orphans: first_seen_date_key=0, source_file_id=0, vehicle_key=0, dealer_key=0, location_key=0 |
| null_rates | PASS | no | see below |
| target_distribution | PASS | no | see below |
| last_seen_before_first_seen | PASS | no | see below |

## null_rates

| Table | Column | NULL share |
|---|---|---|
| fact_listing | listing_key | 0.000 |
| fact_listing | first_seen_date_key | 0.000 |
| fact_listing | source_file_id | 0.000 |
| fact_listing | source_row_number | 0.000 |
| fact_listing | listing_id | 0.000 |
| fact_listing | vehicle_key | 0.000 |
| fact_listing | dealer_key | 0.000 |
| fact_listing | location_key | 0.001 |
| fact_listing | first_seen_at | 0.000 |
| fact_listing | last_seen_at | 0.000 |
| fact_listing | mileage | 0.013 |
| fact_listing | days_on_market | 0.000 |
| fact_listing | days_at_dealer | 0.000 |
| fact_listing | price_differential | 0.184 |
| fact_listing | deal_rating_key | 0.000 |
| fact_listing | accident_count | 0.098 |
| fact_listing | owner_count | 0.140 |
| fact_listing | has_vehicle_history_report | 0.093 |
| fact_listing | images_count | 0.173 |
| fact_listing | options_count | 0.037 |
| fact_listing | high_inventory_age | 0.000 |
| dim_vehicle | vehicle_key | 0.000 |
| dim_vehicle | vehicle_profile_hash | 0.000 |
| dim_vehicle | model_year | 0.000 |
| dim_vehicle | make | 0.000 |
| dim_vehicle | model | 0.000 |
| dim_vehicle | trim_name | 0.036 |
| dim_vehicle | body_style | 0.002 |
| dim_vehicle | fuel_type | 0.019 |
| dim_vehicle | drivetrain | 0.041 |
| dim_vehicle | transmission | 0.036 |
| dim_vehicle | engine | 0.019 |
| dim_vehicle | vehicle_condition | 0.000 |
| dim_dealer | dealer_key | 0.000 |
| dim_dealer | seller_id | 0.000 |
| dim_dealer | dealer_profile_hash | 0.000 |
| dim_dealer | seller_name | 1.000 |
| dim_dealer | seller_type | 0.000 |
| dim_dealer | is_franchise_dealer | 0.423 |
| dim_dealer | seller_sales_status | 0.000 |
| dim_dealer | seller_rating | 0.035 |
| dim_dealer | seller_review_count | 0.035 |
| dim_location | location_key | 0.000 |
| dim_location | location_natural_key | 0.000 |
| dim_location | seller_country | 0.000 |
| dim_location | seller_state | 0.000 |
| dim_location | census_region | 0.000 |
| dim_location | seller_city | 0.000 |
| dim_location | seller_postal_code | 0.000 |
| dim_location | seller_latitude | 1.000 |
| dim_location | seller_longitude | 1.000 |

## target_distribution

high_inventory_age 0: 60,446; 1: 5,657; NULL: 0; aged share 0.086 (of non-NULL)

## last_seen_before_first_seen

0 rows have last_seen_at earlier than first_seen_at (loaded unchanged)
