"""New mixed-lane routing tests; inputs here never certify an actual market."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from src.research_simplified import hybrid_personal_formal_a_board as board
from src.production.integration.current_v2_genesis_contexts import V2VerifiedGenesisAssetEvaluation
from src.research_simplified import hybrid_simple_backup as backup

class TestV2DailyBoardEntry(unittest.TestCase):
    def test_unproved_typed_v2_is_never_a_verified_current_asset(self):
        at=datetime.now(timezone.utc)
        a=next(a for a in board.roster_rows() if a['instrument_id']=='G18')
        item=V2VerifiedGenesisAssetEvaluation(None,a,{},(),{})
        batch=board.CurrentInventory('PRIVATE_CURRENT_PRODUCT',at,(item,))
        r=board._consume(batch,at,authorized_assets={'G18'})
        self.assertIsNone(r.actual_pool('global'))
        self.assertFalse(r.serialized()['formal_A_board_complete'])
        self.assertFalse(board._consume(board.CurrentInventory('SYNTHETIC_ONLY',at,(item,)),at,synthetic=True,authorized_assets={'G18'}).serialized()['formal_A_board_complete'])
        with tempfile.TemporaryDirectory() as d:
            root=backup.private(Path(d)/'state'); db=root/'daily-runs.sqlite'
            with sqlite3.connect(db) as conn: conn.execute('CREATE TABLE runs(day TEXT PRIMARY KEY)')
            db.chmod(0o600); folder=backup.private(root/'formal-v2')
            with patch('src.production.integration.current_inventory_producer.produce_actual_current_inventory',return_value=batch) as call:
                result=board.production_current(folder,assets=('G18',),analysis_at=at,state_db=db)
            call.assert_called_once()
            self.assertEqual(result.diagnostics['event_state_checkpoint']['checkpoint_count'],0)
            self.assertIsNone(result.actual_pool('global'))
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM formal_v2_inventory_checkpoint_v1').fetchone()[0],0)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM formal_v2_inventory_observation_v1').fetchone()[0],1)

    def test_v2_consumer_dispatch_and_persistence_precede_ranking(self):
        # Routing-only fake producer and verifiers. The test asserts dispatch
        # and normal rank invocation, never actual market/source qualification.
        at=datetime.now(timezone.utc)
        a=next(a for a in board.roster_rows() if a['instrument_id']=='G18')
        item=V2VerifiedGenesisAssetEvaluation(None,a,{},(),{})
        batch=board.CurrentInventory('PRIVATE_CURRENT_PRODUCT',at,(item,))
        with tempfile.TemporaryDirectory() as d:
            root=backup.private(Path(d)/'state'); db=root/'daily-runs.sqlite'
            with sqlite3.connect(db) as conn: conn.execute('CREATE TABLE runs(day TEXT PRIMARY KEY)')
            db.chmod(0o600); folder=backup.private(root/'formal-v2')
            with patch('src.production.integration.current_inventory_producer.produce_actual_current_inventory',return_value=batch) as produce, \
                 patch('src.production.lifecycle.formal_v2_inventory_state._actual_payload',return_value={'routing_fixture':True}) as prepare, \
                 patch('src.production.lifecycle.formal_v2_inventory_state._save',return_value={'instrument_id':'G18','status':'V2_INVENTORY_CHECKPOINTED'}) as save, \
                 patch('src.production.integration.current_v2_genesis_contexts.assess_verified_v2_genesis_evaluation',return_value={'routing_fixture':True}) as assess, \
                 patch.object(board,'rank_boards',return_value={'boards':{'global_opportunities':[]},'excluded':{},'reserve_used':False}) as rank:
                result=board.production_current(folder,assets=('G18',),analysis_at=at,state_db=db)
            for call in (produce,prepare,save,assess,rank):call.assert_called_once()
            self.assertEqual(result.diagnostics['event_state_checkpoint']['checkpoint_count'],1)
            self.assertEqual(result.pools['global']['status'],'PARTIAL_VERIFIED_SCOPE')
            self.assertFalse(result.serialized()['formal_A_board_complete'])
