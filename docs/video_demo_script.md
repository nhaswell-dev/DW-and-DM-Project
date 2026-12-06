# Video demo plan (about 10–11 minutes)

Record the video as short clips, then join them into one MP4. The word-for-word script is in the slide deck's speaker notes: open the deck, press **N** to show the notes, and read them. Each demo cue in the notes looks like `[DEMO CLIP 3, ...]`.

Don't embed the demo clips inside the slides. Embedded video is compressed again when it's exported, and a clip that fails to play during recording means starting over. Recording separately also means one mistake costs only that clip.

**Before you record**

- Open these and leave them ready:
  - the slide deck in Present mode, with speaker notes on a second screen or printed
  - Tableau Public with `dashboard/cargurus_inventory_aging.twbx`
  - a terminal in the repo folder
  - VS Code (or Finder) on the repo
  - `notebooks/01_eda.ipynb` and `notebooks/02_models.ipynb`, already run
- Close `.env` and anything else showing credentials. Don't open `.env` on camera.
- Check that MySQL is running: `mysql.server status`, or the MySQL pane in System Settings. (Only needed if you show the optional OLAP query.)
- Record each clip with QuickTime: File → New Screen Recording, with the microphone on.

## The clips, in order

| # | What | Slides or screen | Notes cue |
|---|---|---|---|
| A | Title, question, data, schema | slides 1–4 | read notes |
| 1 | Schema in the editor | `sql/01_schema.sql`, the `fact_listing` table: unique key on `listing_id`, five foreign keys | DEMO CLIP 1 |
| B | ETL slide | slide 5 | read notes |
| 2 | Tests and reconciliation | run `.venv/bin/python -m pytest -q` (about a minute; talk while it runs), then open `docs/reconciliation_report.md`: 71 of 71 files, 66,103 rows, 0 duplicates, 0 orphans | DEMO CLIP 2 |
| C | OLAP and EDA slides | slides 6–7 | read notes |
| 3 | Leakage check | `notebooks/01_eda.ipynb`, scroll to the leakage check | DEMO CLIP 3 |
| D | Model design and results | slides 8–9 | read notes |
| 4 | Models notebook | `notebooks/02_models.ipynb`, the metrics table and confusion matrix | DEMO CLIP 4 |
| E | Drivers and dashboard intro | slides 10–11 | read notes |
| 5 | Tableau, all five pages | Page 1: set Vehicle Condition to CPO, then clear. Page 3: hover Kentucky, set Census Region to Midwest, then clear. Pages 2, 4, 5: point and read. | DEMO CLIP 5 |
| F | Text-to-SQL, limits, conclusion | slides 13–15 (skip slide 12 if Tableau was shown live) | read notes |
| 6 | Optional: text-to-SQL output | `llm/results/summary.csv`; in `llm/results/predictions.jsonl` search `"q20", "condition": "few_shot"` to show the copied `census_region = 'Northeast'` filter | OPTIONAL DEMO CLIP 6 |

Letters are slide-narration clips; numbers are screen demos. You can also record each lettered block plus the demo after it as one clip, if that's easier.

Optional, only if there's time in clip 2: run one OLAP view in MySQL Workbench or the `mysql` client:

```sql
SELECT * FROM cargurus_dw.v_aging_rollup_geo LIMIT 10;
```

## Joining the clips

1. Open clip A in QuickTime Player.
2. Edit → Add Clip to End, and pick the next clip. Repeat in order.
3. File → Export As → 1080p. That saves one `.mov` file. If D2L asks for MP4 instead, open the `.mov` in iMovie and use File → Share → File, which saves an MP4.

## Length

Read at a normal pace, the notes run about 11 minutes. Skipping slide 12 and clip 6 brings it to about 10.

## After recording

- Watch it once at 1.5× speed and check that no password or `.env` content appears.
- If the file is over D2L's upload limit, upload it to YouTube (Unlisted) or OneDrive and submit the link instead.
