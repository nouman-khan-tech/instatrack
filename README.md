# InstaTrack

Streamlit dashboard for monitoring public Instagram profile observations and comparing complete follower/following snapshots. Includes seven pages, CSV/JSON imports, Plotly charts, exports, alerts and scheduled checks.

## Architecture

```mermaid
flowchart LR
    P[Public page / optional API / CSV] --> C[Collectors]
    C --> S[Observation and snapshot services]
    S --> D[(SQLite)]
    D --> E[Change engine and notifications]
    D --> U[Streamlit pages]
    A[Daily CLI / GitHub Actions] --> C
```

SQLite is the supported runtime database. The schema is designed for a future PostgreSQL migration. A PostgreSQL driver and repository adapter are not implemented.

## Local setup

Python 3.12 is used for testing.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
python scripts/smoke_demo.py
python -m streamlit run streamlit_app.py
```

The database defaults to `data/instatrack.db`. Set `INSTA_DB_PATH` to change its location. Local databases, credentials and virtual environments are excluded from Git.

## Live monitoring

Open **Live public profile** on Dashboard or Monitored Accounts, enter a handle or profile URL, and select a source. Fetch the profile and optionally enable daily checks. Profile observations are stored separately from complete relationship snapshots.

- The public page can be blocked or change structure. Private, restricted and unverifiable profiles are rejected.
- Optional Apify access uses the Pomlabs profile actor with `APIFY_TOKEN`.
- Optional RapidAPI access uses IG User API with `RAPIDAPI_KEY` and `RAPIDAPI_HOST=ig-user-api.p.rapidapi.com`.
- API calls can incur charges. Relationship snapshots require complete lists with exact matching counts. Capped or blocked results do not produce unfollow events.
- Instagram's official APIs do not expose complete follower/following username lists for arbitrary public accounts. No Instagram passwords, cookies or login sessions are used. Review platform and provider terms before collecting data.

Set environment variables or copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`. The `.env.example` file documents shell variables and is not loaded automatically.

## Import and export

Use **Settings** or the live panel's manual fallback to import a complete CSV/JSON snapshot. Templates are in `sample_data/`. Wide CSV requires both `followers` and `following` columns. Long CSV requires `list_type,username` and entries for both relations. Use JSON with both arrays when a relation is empty. Keep demo and real accounts separate.

Activity, gained and lost pages export filtered CSV with canonical provenance and timestamps. Settings provides a consistent SQLite backup and a full JSON export. Deletion requires confirmation and is permanent.

## Scheduled checks

```powershell
python scripts/scheduled_check.py
```

The GitHub Actions workflow runs daily at 06:00 UTC and supports manual dispatch. Set `INSTA_LIVE_ACCOUNTS` to comma-separated handles in repository Actions variables. Optionally set `INSTA_LIVE_PROVIDER` to `apify` or `rapidapi` and `INSTA_LIVE_LISTS=true`. The default is `public_page`. Store API and alert credentials in Actions secrets.

Actions uses a separate SQLite database restored from the Actions cache. Cache eviction can reset history and pull requests may access caches. Use only non-sensitive data and keep independent backups. Missing alert credentials produce dry-run records. Scheduled workflows run on the default branch and may be delayed.

## Streamlit Community Cloud

1. Push the repository to GitHub and open [Streamlit Community Cloud](https://share.streamlit.io).
2. Select the repository, branch and `streamlit_app.py`.
3. In **Advanced settings**, choose Python 3.12 and paste the desired TOML secrets. Set `INSTA_REQUIRE_AUTH = "true"` and a strong `INSTA_APP_PASSWORD` for the shared access gate. See the [Streamlit deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy).
4. Deploy. Keep the app private where possible. The shared password gate is intended for a trusted single group and has no individual accounts or rate limiting.

Cloud filesystems are ephemeral. Download backups regularly. The app and Actions do not share storage. Durable multi-user deployment requires a persistent database and stronger identity controls.

## Screenshots

![Dashboard with illustrative demo data](docs/screenshots/dashboard-demo.png)

## Verification

```powershell
python -m ruff check --isolated --select F,E9,I .
python -m pytest -q
python scripts/smoke_demo.py
```

CI runs lint and tests on pushes and pull requests. Live provider responses require your own credentials and are covered by mocked tests.

## License

MIT. See [LICENSE](LICENSE).
