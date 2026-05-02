# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Pipeline

```bash
python main.py
```

No build system, test framework, or linting configuration exists. The project is run directly via Python.

## Configuration

Credentials are stored in `assets/SECRETS.ini`:
```ini
[credentials]
username = ...
password = ...

[utr_sign_in]
username = ...
password = ...
```

Season and target level are hardcoded at the top of `main.py`:
```python
SEASON = 'spring_2026'
TARGET_LEVEL = 3.5
```

## Architecture

This is a Selenium-based ETL pipeline that scrapes USTA TennisLink to analyze player performance in local tennis leagues.

### Data Flow

```
USTA TennisLink → scrape_data.py → raw CSVs → clean_data.py → cleaned CSVs
```

1. **`main.py`** — orchestrates the full pipeline: login, scrape teams/players, fetch WTN ratings, parse match histories, clean and enrich data, write output CSVs
2. **`pipeline/scrape_data.py`** — all Selenium scraping: login, team/player enumeration, WTN lookups, match history parsing
3. **`pipeline/clean_data.py`** — data enrichment: score parsing, strength index calculation, WTN backfilling, player stat aggregation

### Output Files (`assets/`)

- `raw_all_players_{season}_{level}.csv` — scraped player roster with WTN ratings
- `raw_all_matches_histories_{season}_{level}.csv` — raw match results
- `cleaned_player_data_{season}_{level}.csv` — enriched player stats with strength metrics
- `cleaned_all_match_histories_{season}_{level}.csv` — enriched match data

### Strength Index Calculation (`clean_data.py`)

Player performance uses an Elo-inspired formula:
- `s` = actual game win ratio in a match
- `e` = expected win ratio based on WTN differential between players
- `p` = performance (s − e)
- `m` = magnitude (log of absolute game differential)
- `strength_index` = p × m × K (K=10)

Aggregated per player across all valid matches to produce a net strength score.

### Match Parsing

`parse_match_data_v2()` in `scrape_data.py` handles three match formats from the USTA site: **league**, **tournament**, and **flex**. The format detection logic is complex because the HTML structure varies significantly between them.

### LLM-Based Scrapers

`pipeline/scrape_data_claude.py` and `pipeline/scrape_data_chatgpt.py` are experimental alternatives to the Selenium parser that use LLMs to extract match data from page HTML. They are not used in `main.py` and are works in progress.

### EDA Notebooks (`eda/`)

Jupyter notebooks for one-off investigations: filling missing WTN ratings, UTR scraping, data cleanup exploration. These are standalone and not part of the main pipeline.
