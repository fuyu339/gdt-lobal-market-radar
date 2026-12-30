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
        self.assertIsNone(r.diagnostics['actual_current_inventory_verified_rr_paths'])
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
                 patch('src.production.integration.current_v2_genesis_contexts.assess_verified_v2_genesis_evaluation',return_value={'routing_fixture':True,'plans':(
                     {'formal_path_rr_receipt_verified':True,'formal_path_rr_evidence':{'formal_net_RR':1.8,'actual_known_at':at.isoformat()}},
                     {'formal_path_rr_receipt_verified':True,'formal_path_rr_evidence':{'formal_net_RR':1.8,'actual_known_at':'2020-01-01T00:00:00Z'}},
                     {'formal_path_rr_receipt_verified':False,'formal_path_rr_evidence':{'formal_net_RR':999,'actual_known_at':at.isoformat()}})}) as assess, \
                 patch.object(board,'rank_boards',return_value={'boards':{'global_opportunities':[]},'excluded':{},'reserve_used':False}) as rank:
                result=board.production_current(folder,assets=('G18',),analysis_at=at,state_db=db)
            for call in (produce,prepare,save,assess,rank):call.assert_called_once()
            self.assertEqual(result.diagnostics['event_state_checkpoint']['checkpoint_count'],1)
            self.assertEqual(result.pools['global']['status'],'PARTIAL_VERIFIED_SCOPE')
            self.assertEqual(result.diagnostics['actual_current_inventory_verified_rr_paths'],1)
            self.assertFalse(result.serialized()['formal_A_board_complete'])

    def test_missing_next_day_v2_input_retains_prior_reference(self):
        from datetime import timedelta
        from src.production.lifecycle import formal_v2_inventory_state as v2
        from src.production.lifecycle.formal_current_inventory_state import canonical,digest,iso
        at=datetime.now(timezone.utc)
        previous=iso(at-timedelta(days=1))
        # Storage-only fixture, not a certified current proof. Unknown on
        # missing next-day inputs must identify and preserve it byte-exactly.
        payload={'schema':v2.SCHEMA,'lane':v2.ACTUAL,'instrument_id':'G18','decision_at':previous}
        raw=canonical(payload).decode();pin=digest(payload)
        batch=board.CurrentInventory('PRIVATE_CURRENT_PRODUCT',at,(),(('G18','FORMAL_A_CURRENT_TRUST_NOT_REGISTERED'),))
        with tempfile.TemporaryDirectory() as d:
            root=backup.private(Path(d)/'state');db=root/'daily-runs.sqlite'
            with sqlite3.connect(db) as conn:
                conn.executescript(v2.DDL)
                conn.execute('INSERT INTO formal_v2_inventory_checkpoint_v1 VALUES(?,?,?,?,?)',(v2.ACTUAL,'G18',previous,raw,pin))
            db.chmod(0o600);folder=backup.private(root/'formal-v2')
            with patch('src.production.integration.current_inventory_producer.produce_actual_current_inventory',return_value=batch):
                r=board.production_current(folder,assets=('G18',),analysis_at=at,state_db=db)
            self.assertIsNone(r.actual_pool('global'))
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute('SELECT payload,payload_sha256 FROM formal_v2_inventory_checkpoint_v1').fetchall(),[(raw,pin)])
                self.assertEqual(conn.execute('SELECT status,retained_head_sha256 FROM formal_v2_inventory_observation_v1').fetchall(),[('V2_STATE_UNKNOWN_PRIOR_PRESERVED',pin)])
