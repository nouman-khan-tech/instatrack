from pathlib import Path

from streamlit.testing.v1 import AppTest

ENTRY = Path(__file__).resolve().parents[1] / "streamlit_app.py"


def test_pages_start_with_isolated_database(tmp_path, monkeypatch):
    monkeypatch.setenv("INSTA_DB_PATH", str(tmp_path / "ui.db"))
    monkeypatch.setenv("INSTA_REQUIRE_AUTH", "false")
    monkeypatch.setenv("INSTA_APP_PASSWORD", "")
    monkeypatch.delenv("INSTA_DATABASE_URL", raising=False)
    app = AppTest.from_file(ENTRY, default_timeout=30).run()
    assert not app.exception
    for page in ("accounts", "gained", "lost", "activity", "notifications", "settings"):
        app.switch_page(f"app_pages/{page}.py").run()
        assert not app.exception


def test_required_auth_fails_closed(tmp_path, monkeypatch):
    db = tmp_path / "private.db"
    monkeypatch.setenv("INSTA_DB_PATH", str(db))
    monkeypatch.setenv("INSTA_REQUIRE_AUTH", "true")
    monkeypatch.setenv("INSTA_APP_PASSWORD", "")
    app = AppTest.from_file(ENTRY).run()
    assert app.error
    assert not db.exists()
