# InstaTrack — Instagram Public Account Monitoring

A zero-budget, compliance-first web application built with **Python 3.12**, **Streamlit**, **SQLite** (PostgreSQL-ready schema), **Pandas**, and **Plotly**.

## Compliance & Technical Reality

Instagram's official APIs do **not** expose complete follower/following username lists for arbitrary public accounts. InstaTrack supports public-page observations and optional third-party providers:

## Live public monitoring

1. Install dependencies and launch the app using the local commands below.
2. Open **Live public profile** on Dashboard or Monitored Accounts. Enter a profile URL or handle and select a source.
3. Select **Fetch Live Data & Snapshot**. Public metrics are saved even when complete relationship lists are unavailable. Use the manual CSV/JSON fallback for username changes.
4. Optionally enable daily checks. Run `python scripts/scheduled_check.py` daily on the same machine and database.

Copy `.env.example` for variable names. Set environment variables or put equivalent keys in `.streamlit/secrets.toml` or Streamlit Cloud Secrets. The app does not automatically load a `.env` file.

- `APIFY_TOKEN` enables the [Pomlabs profile actor](https://apify.com/pomlabs/instagram-profile-scraper). List requests can incur substantial per-result costs.
- `RAPIDAPI_KEY` and `RAPIDAPI_HOST=ig-user-api.p.rapidapi.com` enable the [IG User API](https://rapidapi.com/nikitusllp/api/ig-user-api). Other RapidAPI hosts have different interfaces and are not supported.
- Public-page access may be blocked or omit data. OG counts may be rounded. Private or unverifiable profiles are rejected. No Instagram credentials, cookies or session files are used. Instaloader session access is deliberately unsupported.
- Relationship snapshots require both complete lists and matching exact counts. Partial, capped or rate-limited results never generate unfollow events. Engagement and frequency are estimates from available recent posts.

For GitHub Actions, set provider credentials in repository **Actions secrets** and set `INSTA_LIVE_ACCOUNTS` to comma-separated handles in **Actions variables**. Optionally set `INSTA_LIVE_PROVIDER` to `apify` or `rapidapi` and `INSTA_LIVE_LISTS=true` to request lists. The default provider is `public_page`. Actions uses its own cached database, independent of the local app.

Provider responses, pricing and availability can change. Use only data you are permitted to collect and review Instagram and provider terms.

The existing import and demo paths remain available:

- **No login-wall scraping**, private/undocumented endpoints, proxy rotation, or password/session storage.
- **No fabricated automatic retrieval** for arbitrary public profiles.
- **Pluggable Collector Interface** supporting:
  1. Manual **CSV / JSON snapshot imports** (including Meta "Download Your Information" JSON exports).
  2. **Authorized API / Meta business export adapter** (placeholder ready for supported APIs).
  3. **Demo / simulation generator** clearly labeled as illustrative data.
- **Honest timestamp tracking** separating `snapshot_date`, `detected_at`, and optional `actual_event_time`.

## Local Setup & Run Instructions

```powershell
# 1. Create and activate a Python 3.12 virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install dependencies
python -m pip install -r requirements-dev.txt

# 3. Run automated unit & integration tests
python -m pytest -q

# 4. Launch the Streamlit web app
streamlit run streamlit_app.py
```

The SQLite database is auto-created at `data/instatrack.db` and excluded from Git.

## Optional Alerts Configuration (Email / Telegram)

Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` (gitignored) or configure environment variables / Streamlit Community Cloud Secrets:

- `INSTA_SMTP_HOST`, `INSTA_SMTP_PORT`, `INSTA_SMTP_USER`, `INSTA_SMTP_PASSWORD`, `INSTA_EMAIL_FROM`, `INSTA_EMAIL_TO`
- `INSTA_TELEGRAM_BOT_TOKEN`, `INSTA_TELEGRAM_CHAT_ID`

When credentials are not configured, alerts automatically run in safe **dry-run mode**.
Use `.env.example` as a template for shell environment variables. The app reads environment variables and Streamlit secrets directly. It does not automatically load a `.env` file. Repeated identical alerts are suppressed per channel and account.

## Scheduled Checks (GitHub Actions Free Tier)

`.github/workflows/scheduled_check.yml` runs tests and `scripts/scheduled_check.py` daily at `06:00 UTC` (and supports manual `workflow_dispatch`). The runner processes CSV/JSON files in `data/inbox/<username>_<YYYY-MM-DD>.(csv|json)` and checks stored diffs. It cannot retrieve new Instagram data by itself.

GitHub Actions restores and saves the SQLite database using the Actions cache. Cache eviction can reset history, and caches may be accessible to pull requests. Use only non-sensitive data in this workflow and keep an independent backup. Local and Actions databases are separate. GitHub usage and cache quotas apply.

Run the same check locally with `python scripts/scheduled_check.py`. Repeated imports do not send alerts unless new changes are recorded.
Enable Actions in the repository, then use **Actions → InstaTrack Scheduled Check → Run workflow** for a manual run. Configure optional credentials under **Settings → Secrets and variables → Actions**. Successful checks update account check times and monitoring logs. Failed runs log an error when the database is available.

## Streamlit Community Cloud Deployment

1. Open https://share.streamlit.io and sign in with GitHub.
2. Select your repository and branch, with main file `streamlit_app.py`.
3. Optionally paste secrets from `.streamlit/secrets.toml.example` under **Advanced settings -> Secrets**.
4. Deploy. Streamlit Cloud uses an ephemeral filesystem. Download SQLite/JSON backups from **Settings**. Persistent hosted storage would require a database integration beyond the current SQLite implementation.

## 10-Part Build Checklist

- [x] **Part 1:** Scaffold, dark theme, SQLite schema, DB bootstrap, multipage shell
- [x] **Part 2:** URL/username validators & full DB repository CRUD layer
- [x] **Part 3:** Pluggable Collector Interface (CSV/JSON, authorized adapter, demo generator)
- [x] **Part 4:** Idempotent change detection engine & snapshot ingestion service
- [x] **Part 5:** Monitored Accounts page
- [x] **Part 6:** Dashboard KPIs, Plotly charts & recent activity
- [x] **Part 7:** New/Lost followers & following tables with CSV export
- [x] **Part 8:** Activity History timeline & search
- [x] **Part 9:** Email/Telegram notifications with dry-run mode
- [x] **Part 10:** Settings, backup/delete, GitHub Actions scheduler, tests & cloud polish
