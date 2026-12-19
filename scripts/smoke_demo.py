"""Run the sample collector and diff in a temporary database."""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.collectors.csv_json import ManualFileCollector
from src.services.ingestion import ingest_snapshot


def main() -> None:
    collector = ManualFileCollector()
    with tempfile.TemporaryDirectory() as directory:
        db = Path(directory) / "smoke.db"
        for day, filename in (("2026-01-01", "followers_following.csv"),
                              ("2026-01-02", "followers_following_next.csv")):
            payload = collector.collect("sample_creator", day, file_path=ROOT / "sample_data" / filename)
            result = ingest_snapshot(payload, db_path=db)
            print(f"{day}: {result.new_changes_inserted} changes")
        assert result.new_changes_inserted == 4
        assert ingest_snapshot(payload, db_path=db).new_changes_inserted == 0
    print("Sample diff and duplicate checks passed.")


if __name__ == "__main__":
    main()
