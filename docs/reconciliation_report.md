# Reconciliation report

Run at 2026-11-10T15:05:11.

| Check | Result | Blocking | Detail |
|---|---|---|---|
| files_loaded | PASS | yes | all 71 manifest files LOADED |
| row_counts_match | PASS | yes | all 71 files match |
| fact_total | PASS | yes | 66,103 fact rows; manifest 66,103 rows across 71 files |
| no_duplicate_listing_ids | PASS | yes | 0 repeated listing_id values |
| no_orphan_fks | PASS | yes | orphans: first_seen_date_key=0, source_file_id=0, vehicle_key=0, dealer_key=0, location_key=0 |
| null_rates | PASS | no | see below |
| target_distribution | PASS | no | see below |
| last_seen_before_first_seen | PASS | no | see below |

## null_rates

| Column | NULL share |
|---|---|
| listing_key | 0.000 |
| first_seen_date_key | 0.000 |
| source_file_id | 0.000 |
| source_row_number | 0.000 |
| listing_id | 0.000 |
| vehicle_key | 0.000 |
| dealer_key | 0.000 |
| location_key | 0.001 |
| first_seen_at | 0.000 |
| last_seen_at | 0.000 |
| mileage | 0.013 |
| days_on_market | 0.000 |
| days_at_dealer | 0.000 |
| price_differential | 0.184 |
| deal_rating_key | 0.000 |
| accident_count | 0.098 |
| owner_count | 0.140 |
| has_vehicle_history_report | 0.093 |
| images_count | 0.173 |
| options_count | 0.037 |
| high_inventory_age | 0.000 |

## target_distribution

high_inventory_age 0: 60,446; 1: 5,657; NULL: 0; aged share 0.086 (of non-NULL)

## last_seen_before_first_seen

0 rows have last_seen_at earlier than first_seen_at (loaded unchanged)
