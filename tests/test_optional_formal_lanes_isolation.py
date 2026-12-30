from datetime import datetime,timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from src.research_simplified.hybrid_personal_core import _optional_formal_lanes

class TestOptionalFormalLanes(TestCase):
    def test_independent_failure_never_mints_actual_or_hides_status(self):
        now=datetime.now(timezone.utc)
        with patch('src.research_simplified.hybrid_personal_formal_v2.evaluate',side_effect=RuntimeError('private source detail')),patch('src.research_simplified.hybrid_personal_formal_a_board.production_current',side_effect=RuntimeError('private state detail')),patch('src.production.integration.current_attention_producer.produce_private_current_attention',side_effect=RuntimeError('private evidence detail')):
            paths,board,attention=_optional_formal_lanes(Path('/private-fixture'),('G18',),now)
        self.assertEqual(paths['formal_net_RR'],'UNKNOWN');self.assertIn('RUNTIME_ERROR',paths['reason']);self.assertFalse(board.serialized()['formal_A_board_complete'])
        self.assertEqual(attention['coverage'],'UNKNOWN');self.assertIn('RUNTIME_ERROR',attention['reason']);self.assertNotIn('private',paths['reason'])
    def test_a_unknown_does_not_block_independent_attention_call(self):
        now=datetime.now(timezone.utc);expected={'coverage':'UNKNOWN','formal_trade_eligible':None,'global_attention':[],'etf_attention':[]}
        with patch('src.research_simplified.hybrid_personal_formal_a_board.production_current',side_effect=ValueError('fixture')),patch('src.production.integration.current_attention_producer.produce_private_current_attention',return_value=expected) as a:
            paths,board,attention=_optional_formal_lanes(Path('/missing-fixture'),('G18',),now)
        a.assert_called_once();self.assertEqual(attention,expected);self.assertFalse(board.serialized()['formal_A_board_complete'])
