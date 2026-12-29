"""Independent pure synthetic metadata; no licensed market data."""
import unittest
from datetime import datetime, timezone
from src.production.publication import PublicExport, _hash
from src.production.publication.hybrid_release_order import check_order


def make(day, source_day=None, key="TEST_ONLY", **extra):
    def stamp(d): return datetime(2026, 1, d, tzinfo=timezone.utc).isoformat()
    item = {"status": "UNKNOWN"} if source_day is None else {
        "status": "COMPUTED", "provenance": {"source_as_of": stamp(source_day)}}
    payload = {"schema_version": "v4.2-public-derived-1", "as_of": stamp(day),
               "asset_rows": [{"instrument_id": key, "market": item, "reference": {"status": "UNKNOWN"}}], **extra}
    return PublicExport(payload, _hash(payload))


class HybridOrderTests(unittest.TestCase):
    def setUp(self): self.old = make(3, 2)
    def check(self, candidate, **kwargs):
        return check_order(self.old, candidate, expected_previous_sha=kwargs.pop("head",self.old.content_sha256), **kwargs)
    def test_new_and_first(self):
        self.assertEqual(self.check(make(4,3)), "ORDER_OK_REQUIRES_PUBLISHER_CAS")
        self.assertEqual(check_order(None, self.old, expected_previous_sha=None, initial_publication=True),
                         "ORDER_OK_INITIAL_REQUIRES_PUBLISHER_CAS")
    def test_old_and_duplicate_conflict(self):
        self.assertEqual(self.check(self.old), "DUPLICATE_DO_NOT_PUBLISH")
        with self.assertRaisesRegex(ValueError,"STALE"): self.check(make(2,2))
        with self.assertRaisesRegex(ValueError,"CUTOFF_CONFLICT"): self.check(make(3,1))
    def test_race_and_missing_head(self):
        with self.assertRaisesRegex(ValueError,"HEAD_CHANGED"): self.check(make(4,3),head="wrong")
        with self.assertRaisesRegex(ValueError,"HEAD_UNKNOWN"): check_order(None,self.old,expected_previous_sha=None)
    def test_source_regression_and_roster(self):
        with self.assertRaisesRegex(ValueError,"SOURCE_REGRESSED"): self.check(make(4,1))
        with self.assertRaisesRegex(ValueError,"ROSTER_CHANGED"): self.check(make(4,3,key="OTHER"))
    def test_unknown_no_stale_fallback(self):
        self.assertEqual(self.check(make(4,None)), "ORDER_OK_REQUIRES_PUBLISHER_CAS")
    def test_hash_and_future_provenance(self):
        with self.assertRaisesRegex(ValueError,"RELEASE_HASH"): self.check(PublicExport(make(4,3).payload,"bad"))
        with self.assertRaisesRegex(ValueError,"SOURCE_CLOCK"): self.check(make(4,5))
