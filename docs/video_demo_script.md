# Video demo script (about 8 minutes)

A shot-by-shot plan for the recorded demo. Talk through each shot in your own words. The lines in quotes are a guide, not a script to read word for word.

**Before you record**

- Open these and leave them ready:
  - the slide deck in Present mode
  - Tableau Public with `dashboard/cargurus_inventory_aging.twbx`
  - a terminal in the repo folder
  - VS Code (or Finder) on the repo
  - `notebooks/02_models.ipynb` already run, in Jupyter or VS Code
- Close `.env` and anything else showing credentials. Don't open `.env` on camera.
- Check that MySQL is running: `mysql.server status`, or the MySQL pane in System Settings.
- Record with QuickTime (File → New Screen Recording) or Zoom, with the microphone on. Export as MP4.

## 1. Title and question: 0:00–0:45 (slides 1–2)

- Show slide 1. Say who you are, the course and the project title.
- Show slide 2:
  - "The question is which used-car listings sit unsold past 30 days."
  - "8.6% of 66,103 listings do, so this is an imbalanced problem."
  - Name the five candidate factors from the proposal.

## 2. Data and warehouse: 0:45–2:00 (slides 3–4, then the repo)

- Slide 3:
  - The data is the free CarGurus sample: 71 daily files and 19,614 dealers.
  - Each file is a first-seen cohort.
  - The masked fields are excluded.
- Slide 4: the star schema.
  - The grain is one row per listing.
  - The vehicle dimension is at configuration grain.
  - Census region was added.
  - The lineage table traces every row to its source file.
- Switch to the editor. Open `sql/01_schema.sql` and scroll to the `fact_listing` table: point at the unique key on `listing_id` and the five foreign keys.

## 3. ETL and reconciliation, live: 2:00–3:15 (slide 5, then the terminal)

- Slide 5: name the four stages in one sentence each.
- In the terminal, run the test suite. It takes about a minute, so talk while it runs:

  ```bash
  .venv/bin/python -m pytest -q
  ```

  "Tests were written before the code they test. They cover the parsing rules, the loader, reconciliation, the views and the models."
- Open `docs/reconciliation_report.md`: 71 of 71 files, 66,103 of 66,103 rows, 0 duplicates and 0 orphaned keys.
- Optional, only if you have time: show one OLAP view running in MySQL Workbench or the `mysql` client:

  ```sql
  SELECT * FROM cargurus_dw.v_aging_rollup_geo LIMIT 10;
  ```

## 4. OLAP and EDA: 3:15–4:30 (slides 6–7, then the EDA notebook)

- Slide 6: "Aging varies by vehicle far more than by place: 1% to 24% across segments, but 7.4% to 9.2% across regions."
  - Mention the CPO slice: 24.2% against 7.6%.
  - Mention the GREAT_PRICE reverse-causality caveat.
- Slide 7: the four contrasts.
- Open `notebooks/01_eda.ipynb` and scroll to the leakage check.
  - "Days on market counts from the listing's start, so the seen timestamps leak the target. I excluded them, and days at dealer too."

## 5. Models and results: 4:30–6:00 (slides 8–10, then the models notebook)

- Slide 8: five models, three splits.
  - "I use PR-AUC because guessing 'not aged' every time is already 91.4% accurate."
- Slide 9: the forest wins on every split.
  - It scores 0.423, 0.375 and 0.466, against 0.08–0.10 for the majority baseline.
  - It loses 11% on unseen dealers.
  - Dropping price costs only about 0.04.
- Open `notebooks/02_models.ipynb` and scroll to the metrics table and the confusion matrix.
- Slide 10: the drivers are image count, vehicle age and the franchise flag.
  - Mention that mileage and owner count flip sign once age is held fixed.

## 6. Dashboard, live: 6:00–7:30 (Tableau)

- Page 1, Overview:
  - Read the three KPIs.
  - Point at the 30-day line on the histogram.
  - Set the Vehicle Condition filter to CPO and watch the aged share jump. Then clear it.
- Page 2, Pricing: GREAT_PRICE is at 16.5%. Read the caption on reverse causality.
- Page 3, Geography:
  - Hover over Kentucky on the map.
  - Set Census Region to Midwest, then clear it.
- Page 4, Dealers: the slowest dealer is at 66.7%, and no segment is dominated by one dealer (max 9.5%).
- Page 5, Models: the PR-AUC bars and the confusion matrix on unseen dealers.

## 7. Text-to-SQL: 7:30–8:00 (slide 13)

- "A 1.5-billion-parameter coding model, run on the course GPU server, answered 25 questions about the warehouse. With the schema alone, 52% of its queries returned the right answer. With three worked examples added, 64% did."
- Open `llm/results/summary.csv`: "The examples are all joins. Multi-join questions went from 0% to 80%, but simple aggregations fell from 50% to 0%, because the model started joining tables it didn't need."
- If there's time, show one line from `llm/results/predictions.jsonl`: search for `"q20", "condition": "few_shot"`. The model copied the worked example's `census_region = 'Northeast'` filter into a question that never mentioned a region.

## 8. Limitations and conclusion: 8:00–8:45 (slides 14–15)

- Slide 14: these are associations, not causes; asking price is masked; there is no sale outcome; the daily samples aren't random.
- Slide 15: give the three takeaways and the GitHub link. Say thank you.

## After recording

- Watch it once at 1.5× speed and check that no password or `.env` content appears.
- If the file is over D2L's upload limit, upload it to YouTube (Unlisted) or OneDrive and submit the link instead.
