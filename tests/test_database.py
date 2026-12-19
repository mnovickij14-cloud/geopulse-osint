"""Runs without third-party dependencies: python -m unittest tests.test_database -v."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.database import Database, text_hash, utcnow


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "events.sqlite3")
        self.db.initialize()

    def tearDown(self):
        self.temp.cleanup()

    def event(self, **overrides):
        return {"source_name": "Test", "raw_text": "Test report", "summary": "A test summary",
                "event_type": "info", "severity": "low", "location_name": None, "region_name": None,
                "published_at": utcnow(), **overrides}

    def test_hash_normalizes_whitespace_and_case(self):
        self.assertEqual(text_hash("  Test\n REPORT  "), text_hash("test report"))

    def test_dedup_survives_new_connection(self):
        self.assertTrue(self.db.save(self.event()))
        self.assertFalse(Database(self.db.path).save(self.event()))
        self.assertEqual(len(self.db.events()), 1)

    def test_demo_and_live_never_mix(self):
        self.db.save(self.event(is_demo=1))
        self.assertFalse(self.db.seen("Test report"))
        self.db.save(self.event(is_demo=0))
        self.assertEqual(len(self.db.events(mode="demo")), 1)
        self.assertEqual(len(self.db.events(mode="live")), 1)

    def test_unlocated_events_are_retained(self):
        self.db.save(self.event())
        row = self.db.events()[0]
        self.assertIsNone(row["lat"])
        self.assertEqual(row["geocode_status"], "unresolved")

    def test_filters_and_time_window(self):
        self.db.save(self.event(raw_text="Alert", event_type="air_alert", severity="high"))
        self.db.save(self.event(raw_text="Old report", published_at=(datetime.now(timezone.utc)-timedelta(hours=30)).isoformat()))
        self.assertEqual(len(self.db.events()), 1)
        self.assertEqual(len(self.db.events(event_type="air_alert", severity="high")), 1)
        self.assertEqual(self.db.events(event_type="info"), [])
        self.assertEqual(len(self.db.events(hours=48)), 2)

    def test_unknown_publication_date_uses_ingestion_time(self):
        self.db.save(self.event(published_at=None))
        self.assertEqual(len(self.db.events()), 1)

    def test_query_is_parameterized(self):
        self.db.save(self.event())
        self.assertEqual(self.db.events(search="' OR 1=1 --"), [])
        self.assertEqual(len(self.db.events()), 1)

    def test_negative_geocache_is_different_from_miss(self):
        self.assertEqual(self.db.cached_geocode("unknown"), (False, None))
        self.db.cache_geocode("unknown", None)
        self.assertEqual(self.db.cached_geocode("unknown"), (True, None))
        self.db.cache_geocode("kyiv", {"lat": 50.45, "lon": 30.52})
        self.assertEqual(self.db.cached_geocode("kyiv")[1]["lat"], 50.45)

    def test_irrelevant_posts_are_not_reanalyzed(self):
        self.db.mark_processed("Advertisement")
        self.assertTrue(self.db.seen("ADVERTISEMENT"))
        self.assertEqual(self.db.events(), [])


if __name__ == "__main__":
    unittest.main()
