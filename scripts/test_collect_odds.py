import unittest
from scripts.collect_odds import normalize_event


class OddsNormalizationTests(unittest.TestCase):
    def test_normalizes_prematch_and_keeps_source_identity(self):
        event = {
            "id": "fi-1", "our_event_id": "event-1", "time_status": "0",
            "home": {"name": "СКА"}, "away": {"name": "ЦСКА"},
            "main": {"updated_at": "1789236000", "sp": {
                "full_time_result": {"name": "Full Time Result", "odds": [
                    {"name": "1", "odds": "2.45"},
                    {"name": "Draw", "odds": "3.60"},
                    {"name": "2", "odds": "2.80"},
                ]}
            }}
        }
        rows = normalize_event(event, "2026-12-03T10:00:00+00:00")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["bookmaker"], "Bet365")
        self.assertEqual(rows[0]["event_id"], "event-1")
        self.assertFalse(rows[0]["is_live"])
        self.assertEqual(rows[0]["odds"], 2.45)

    def test_rejects_live_event(self):
        event = {
            "id": "fi-2", "our_event_id": "event-2", "time_status": "1",
            "home": {"name": "A"}, "away": {"name": "B"},
            "main": {"sp": {"winner": {"odds": [{"name": "1", "odds": "2.0"}]}}}
        }
        self.assertEqual(normalize_event(event, "2026-12-03T10:00:00+00:00"), [])


if __name__ == "__main__":
    unittest.main()
