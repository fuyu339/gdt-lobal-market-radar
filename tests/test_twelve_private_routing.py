import unittest
from src.collectors.twelve_private_routing import TwelvePrivateEvidence,route_allowed
class TwelvePrivateRoutingTests(unittest.TestCase):
    def test_pending_or_terminated_account_is_fail_closed(self):
        for ev in (TwelvePrivateEvidence(),TwelvePrivateEvidence(user_authorized=True,account_active=False,
                    exact_dataset_rights=True,ai_service_no_training=True,secure_credential=True,delete_control_verified=True)):
            self.assertFalse(route_allowed(data_kind="RAW_OHLC",destination="DELETE_CONTROLLED_PRIVATE_SOURCE_STORE",evidence=ev))
    def test_private_basic_never_escapes_existing_public_and_immutable_raw_outputs(self):
        ev=TwelvePrivateEvidence(True,True,True,True,True,True,True)
        self.assertTrue(route_allowed(data_kind="RAW_OHLC",destination="DELETE_CONTROLLED_PRIVATE_SOURCE_STORE",evidence=ev))
        for kind in ("RAW_OHLC","RECONSTRUCTIBLE_LEVELS","PRIVATE_DB","NON_RECONSTRUCTIBLE_AGGREGATE"):
            for dst in ("PUBLIC_PAGES","EXISTING_DAILY_REPORT","PUBLIC_GIT","CI_LOG","CI_ARTIFACT","REMOTE_BACKUP_RAW"):
                self.assertFalse(route_allowed(data_kind=kind,destination=dst,evidence=ev))
        self.assertFalse(route_allowed(data_kind="RAW_OHLC",destination="PRIVATE_AGGREGATE_BACKUP",evidence=ev))
        self.assertTrue(route_allowed(data_kind="NON_RECONSTRUCTIBLE_AGGREGATE",destination="PRIVATE_AGGREGATE_BACKUP",evidence=ev))
