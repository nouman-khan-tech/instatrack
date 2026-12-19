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

### Set up live access on Streamlit Cloud

Anonymous Instagram pages often redirect to login (HTTP 302), including for public profiles. A URL alone cannot reliably retrieve data. For the existing Apify integration, create an account at [Apify](https://console.apify.com/), obtain an API token from **Settings → Integrations**, and add the following to **Streamlit app → Settings → Secrets**. API usage may cost money.

```toml
APIFY_TOKEN = "your_actual_apify_token"
```

Save the secrets, reboot the app if needed, choose **Apify API**, enter the profile URL and click **Fetch Live Data & Snapshot**. Never paste Instagram passwords or cookies. The app saves metrics even when complete relationship lists are unavailable. Enable the list option only if needed and review provider charges.

Alternatively, **Meta Business Discovery** requires an authorized Instagram Business/Creator account linked to a Facebook Page, a Meta app and a valid Facebook Login access token with the required permissions. Obtain the linked Instagram user ID using the [Meta API setup guide](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api). Add these secrets instead:

```toml
META_ACCESS_TOKEN = "your_facebook_access_token"
META_IG_USER_ID = "your_linked_instagram_user_id"
META_GRAPH_VERSION = "v27.0"
```

Meta discovery only covers eligible Business/Creator profiles and does not provide follower username lists. Tokens can expire and app review may be required. The app cannot verify credentials until a fetch is attempted.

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

The GitHub Actions workflow runs daily at 06:00 UTC and supports manual dispatch. Set `INSTA_LIVE_ACCOUNTS` to comma-separated handles in repository Actions variables. Set `INSTA_LIVE_PROVIDER` to `apify`, `meta` or `rapidapi` and add the corresponding credentials to Actions secrets separately. Optionally set `INSTA_LIVE_LISTS=true` for supported providers. The default is `public_page`.

The daily checkbox registers a monitor in the app's local database. GitHub Actions uses its own database and does not update Streamlit Cloud history. For a shared history, run the scheduler against the same persistent SQLite file as the app on a host you control. Streamlit Cloud local storage can be reset on reboot.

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
