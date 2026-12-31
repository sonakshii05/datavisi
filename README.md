# StreamScope

A multi-platform streaming catalog dashboard built with Python, Streamlit, Pandas, and Plotly. It loads real CSV datasets and lets you explore, filter, compare, and query titles across platforms without any hardcoded or placeholder data.

## What's Inside

- **Overview** — Total catalog metrics, clickable platform logo cards (Netflix, Amazon Prime Video, Disney+, K-Drama, IMDb), format breakdown, and release-year trend.
- **Netflix Intelligence** — Dedicated drill-down view when you click the Netflix card, with filters (type, release year, country, genre, rating), KPIs, genre/country/rating charts, movie duration & TV season distributions, yearly/monthly `date_added` trends, top directors/cast, auto-calculated takeaways, and a searchable/exportable table.
- **Ask StreamScope** — Natural-language question bar backed by direct Pandas aggregations (no external API key needed). Supports questions like:
  - *Which platform has the most thriller movies?*
  - *Which country produces the most content?*
  - *What genres are growing?*
  - *How many Indian movies are on Netflix?*
  - *Who are the top directors on Netflix?*
  - *What are the top rated K-Dramas?*
- **Platform Explorer** — Search, filter by type/rating/year, and download filtered results as CSV.
- **Content Analysis** — Tabs for genres & countries, ratings/scores/duration, release trends, and a dedicated **K-Dramas** tab (original networks, streaming availability, release trend, top genres, highest-rated list).
- **Platform Comparison** — Side-by-side format mix and release-year growth across loaded platforms.
- **Insights & Settings** — Summary metrics, column completeness table, display toggles, and loaded CSV diagnostics.

## Datasets

CSV files live in `StreamScope/data/` and are loaded automatically (you can also upload additional CSVs from the sidebar):

- `netflix_titles.csv` — 8,807 titles
- `amazon_prime_titles.csv` — 9,668 titles
- `disney_plus_titles.csv` — 1,450 titles
- `IMDB_10000.csv` — 10,000 rows (labeled as a ratings/data source; 296 rows have no release year, and no `type` column is present so they are shown as `Unknown` rather than guessed)
- `kdrama.csv` — 250 titles
- `KdramadatasetMDL.csv` — 2,652 MyDramaList titles (deduplicated against `kdrama.csv` in K-Drama views)

Total: **32,827 raw rows** across 6 files.

## Project Structure

```text
StreamScope/
├── app.py                     # Main Streamlit app and navigation
├── assets/
│   ├── style.css              # Dark theme styling
│   └── logos/                 # Local SVG platform logos
├── data/                      # Real CSV datasets
└── modules/
    ├── ask_analyst.py         # Natural-language query engine (Pandas)
    └── netflix_dashboard.py   # Dedicated Netflix Intelligence view
```

## Run Locally

```powershell
# From the repository root
.\venv\Scripts\activate
streamlit run StreamScope\app.py
```

Or without activating the venv:

```powershell
.\venv\Scripts\streamlit.exe run StreamScope\app.py
```

## Requirements

- Python 3.10+
- `streamlit`
- `pandas`
- `plotly`

## Notes on Data Accuracy

- **Release year vs. date added:** Original release year and the date a title joined a catalog (`date_added`) are analyzed separately.
- **Multi-value fields:** Comma-separated genres, countries, directors, and cast lists are split properly so each listed tag is counted.
- **Missing values:** Blank values are never replaced with fake defaults. Rows missing a release year stay included until you narrow the year slider.
- **Catalog size ≠ viewership:** All counts reflect catalog listings, not streaming hours or popularity.
