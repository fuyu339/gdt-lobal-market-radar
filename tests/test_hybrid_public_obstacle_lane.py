"""No real-source owner is transported by this public code-only projection."""
import unittest
from types import SimpleNamespace
from src.research_simplified.hybrid_fibonacci_context import audit
from src.research_simplified.hybrid_higher_obstacles import evaluate
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory

class PublicObstacleLane(unittest.TestCase):
    def test_private_owner_paths_refused_before_math(self):
        with self.assertRaisesRegex(ValueError,'PUBLIC_FIB_SYNTHETIC_ONLY'):
            audit(SimpleNamespace(frame=[],scope=SimpleNamespace(instrument_id='UNKNOWN',source_id='UNKNOWN')),None)
        with self.assertRaisesRegex(ValueError,'PUBLIC_HIGHER_OBSTACLE_SYNTHETIC_ONLY'):
            evaluate(None,asset='UNKNOWN',instrument='UNKNOWN',source='UNKNOWN',execution_period='D1',execution_frame=None,execution_frame_sha=None,execution_capture_at=None,analysis_at=None,details=None,synthetic=False)
        with self.assertRaisesRegex(ValueError,'PUBLIC_SEVEN_OBSTACLE_SYNTHETIC_ONLY'):
            compile_inventory(None,None,synthetic=False)
