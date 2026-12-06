# Video demo script (about 5–6 minutes)

The assignment asks for a **video demo**. The slides and the report are uploaded separately, so the video shows the working system: the warehouse, the ETL checks, the notebooks and the dashboard. It does not walk through the slides.

Record each clip below as its own QuickTime screen recording, with the microphone on. Save the clips in `~/Movies/DWDM_clips`, numbered in order (`01_intro.mov`, `02_schema.mov`, ...). Claude joins them into one MP4.

Read the plain text aloud. Text in [brackets] is what to do on screen, not what to say.

**Before you record**

- Open these and leave them ready:
  - the slide deck in Present mode, on the title slide (for clips 01 and 08 only)
  - VS Code on the repo
  - a terminal in the repo folder
  - `notebooks/01_eda.ipynb` and `notebooks/02_models.ipynb`, already run
  - Tableau Public with `dashboard/cargurus_inventory_aging.twbx`
- Close `.env` and anything else that shows credentials. Don't open `.env` on camera.

## 01 Intro (about 30 s): title slide

Hi, I'm Nicholas Haswell, and this is the demo for my CS 7050 project on used-vehicle inventory aging. The question is which used-car listings stay on the market for more than 30 days. Only 8.6 percent of the 66,103 CarGurus listings do, so it's an imbalanced problem. I loaded the listings into a MySQL star schema, checked the load end to end, trained models to predict aging, and built a Tableau dashboard. I'll show each of those working.

## 02 Schema (about 30 s): VS Code

[Open `sql/01_schema.sql` and scroll to `fact_listing`.]

The warehouse is a star schema in MySQL. Here's the schema file. This is fact_listing, with one row per listing: the unique key on listing_id, and the five foreign keys to the date, vehicle, dealer and location dimensions and the lineage table, which traces every row back to its source file.

## 03 Tests and reconciliation (about 1 min 15 s): terminal, then VS Code

[Run `.venv/bin/python -m pytest -q`. It takes about a minute, so talk while it runs.]

The ETL has four Python stages: it copies and hashes each daily file, loads each file in its own transaction, loads them all in date order, and then reconciles the result. I'll run the test suite live. The 197 tests cover the parsing rules, the loader, reconciliation, the OLAP views, the models and the text-to-SQL scoring.

[Wait for "197 passed". Open `docs/reconciliation_report.md`.]

All 197 pass. And this is the reconciliation report from today's clean rebuild: 71 of 71 files, 66,103 of 66,103 rows, zero duplicate IDs and zero orphaned keys.

## 04 Leakage check (about 40 s): EDA notebook

[Open `notebooks/01_eda.ipynb` and scroll to the leakage check.]

The exploratory analysis caught a leakage problem. Days on market counts from when the listing started, not from when the dataset first saw it, so the first-seen and last-seen timestamps give away part of the answer, and so does days at dealer. I excluded all of them from the models. I also checked for censoring: if the latest listings hadn't had time to age, the aged share would drop toward the end of the window, and it doesn't.

## 05 Models (about 45 s): models notebook

[Open `notebooks/02_models.ipynb` and scroll to the metrics table.]

I trained five models and scored them on three splits: random, unseen dealers and later dates. I use PR-AUC, because guessing "not aged" every time is already 91 percent accurate. The random forest wins on every split: 0.42 on random, 0.38 on unseen dealers and 0.47 on later dates, against about 0.09 for the baseline.

[Scroll to the confusion matrix.]

Here's the confusion matrix for the forest on unseen dealers. It loses only about 11 percent of its score on dealers it has never seen, so most of its skill doesn't come from recognizing dealers.

## 06 Dashboard (about 1 min 30 s): Tableau

[Page 1.]

The Tableau dashboard reads CSV extracts from the warehouse, so it opens without a database connection. Page one shows the headline numbers: 66,103 listings, 8.6 percent aged, and a median of 7 days. Here's the 30-day line on the histogram. If I set Vehicle Condition to CPO, the aged share jumps to about 24 percent.

[Clear the filter. Page 2.]

On pricing, GREAT_PRICE listings age the most, and the caption explains why: dealers may cut the price on cars that are already sitting, so price can be a result of aging as well as a cause.

[Page 3.]

On the map, Kentucky is one of the slowest states. Setting Census Region to Midwest filters every chart.

[Clear it. Page 4.]

The slowest dealer has 66.7 percent of its listings aged, but no single dealer holds more than 9.5 percent of any segment.

[Page 5.]

And the last page shows the model comparison and the confusion matrix on unseen dealers.

## 07 Text-to-SQL, optional (about 40 s): VS Code

[Open `llm/results/summary.csv`.]

As an optional extra, I tested a 1.5-billion-parameter coding model on the course GPU server, writing SQL for 25 questions about the warehouse. With just the schema, 52 percent of its queries returned the right answer. With three worked examples, 64 percent did. Multi-join questions went from 0 to 80 percent, but simple aggregations fell from 50 percent to zero, because the model started adding joins it didn't need.

[In `llm/results/predictions.jsonl`, search for `"q20", "condition": "few_shot"`.]

Here's one of its mistakes: it copied the example's Northeast filter into a question that never mentioned a region.

## 08 Close (about 15 s): title slide

That's the demo. Newer, low-mileage, certified and franchise-dealer stock sits the longest, and the warehouse, the OLAP views and the models all tell the same story. The code, SQL, notebooks and dashboard are on GitHub at github.com/nhaswell-dev/DW-and-DM-Project. Thanks for watching.

## After recording

- Tell Claude the clips are in `~/Movies/DWDM_clips`. It joins them into one 1080p MP4 and checks the length and file size.
- Watch the result once at 1.5× speed and check that no password or `.env` content appears.
- If the file is over D2L's upload limit, upload it to YouTube (Unlisted) or OneDrive and submit the link instead.
