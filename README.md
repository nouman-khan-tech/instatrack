# InstaTrack — Instagram Public Account Monitoring

A zero-budget, compliance-first web application built with **Python 3.12**, **Streamlit**, **SQLite** (PostgreSQL-ready schema), **Pandas**, and **Plotly**.

## Compliance & Technical Reality

Instagram's official APIs do **not** expose complete follower/following username lists for arbitrary public accounts. InstaTrack enforces strict compliance:

- **No login-wall scraping**, private/undocumented endpoints, proxy rotation, or password/session storage.
- **No fabricated automatic retrieval** for arbitrary public profiles.
- **Pluggable Collector Interface** supporting:
  1. Manual **CSV / JSON snapshot imports** (user-provided username lists).
  2. **Authorized API / Meta business export adapter** (placeholder ready for supported APIs).
  3. **Demo / simulation generator** clearly labeled as illustrative data.
- **Honest timestamp tracking** separating `snapshot_date`, `detected_at`, and optional `actual_event_time`.

## Local Setup & Run Instructions (Windows / macOS / Linux)

```bash
# 1. Create and activate a Python 3.12 virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Verify database initialization
python -c "from src.db.database import get_health_summary; import pprint; pprint.pprint(get_health_summary())"

# 4. Run the Streamlit app
streamlit run streamlit_app.py
```

The SQLite database is automatically created at `data/instatrack.db` on first startup and is excluded from Git via `.gitignore`.

## Environment Variables (Optional)

| Variable | Default | Purpose |
| --- | --- | --- |
| `INSTA_DB_PATH` | `data/instatrack.db` | Custom SQLite database file path |
| `INSTA_DATABASE_URL` | *(empty)* | Future PostgreSQL connection URL hook |
| `INSTA_DEFAULT_SOURCE` | `demo_simulation` | Default provenance source label |
| `INSTA_DEMO_MODE` | `true` | Toggle illustrative demo mode |

## Sequential 10-Part Build Status

- [x] **Part 1:** Scaffold, dark theme, SQLite schema, DB bootstrap, multipage shell
- [x] **Part 2:** URL/username validators & full DB repository CRUD layer
- [ ] **Part 3:** Pluggable Collector Interface (CSV/JSON, authorized adapter, demo generator)
- [ ] **Part 4:** Idempotent change detection engine & snapshot ingestion service
- [ ] **Part 5:** Monitored Accounts page
- [ ] **Part 6:** Dashboard KPIs, Plotly charts & recent activity
- [ ] **Part 7:** New/Lost followers & following tables with CSV export
- [ ] **Part 8:** Activity History timeline & search
- [ ] **Part 9:** Email/Telegram notifications with dry-run mode
- [ ] **Part 10:** Settings, backup/delete, GitHub Actions scheduler, tests & cloud polish
