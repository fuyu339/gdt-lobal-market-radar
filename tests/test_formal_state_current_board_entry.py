import sqlite3, unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from src.research_simplified.hybrid_personal_formal_a_board import production_current,CurrentInventory
from src.research_simplified import hybrid_simple_backup as backup

class TestFormalStateCurrentBoard(unittest.TestCase):
    def test_actual_shared_route_writes_only_unknown_observation_once_and_preserves_private_db(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as d:
            state=backup.private(Path(d)/'state'); db=state/'daily-runs.sqlite'
            with sqlite3.connect(db) as c:c.execute('CREATE TABLE runs(day TEXT PRIMARY KEY,status TEXT NOT NULL)');c.execute("INSERT INTO runs VALUES('2026-12-30','READY_WITH_REPORT')")
            db.chmod(0o600); folder=backup.private(state/'formal-v2')
            expected=CurrentInventory('PRIVATE_CURRENT_PRODUCT',now,(),(('G18','MISSING_COMPLETE_ACTUAL_SCOPE'),))
            with patch('src.production.integration.current_inventory_producer.produce_actual_current_inventory',return_value=expected) as call:
                board=production_current(folder,assets=('G18',),analysis_at=now,state_db=db)
            call.assert_called_once();self.assertEqual(call.call_args.kwargs['prior_state_db'],db);self.assertFalse(board.serialized()['formal_A_board_complete'])
            self.assertEqual(board.diagnostics['event_state_checkpoint']['checkpoint_count'],0)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute('SELECT status FROM runs').fetchone()[0],'READY_WITH_REPORT')
                self.assertEqual(c.execute('SELECT COUNT(*) FROM formal_inventory_checkpoint_v1').fetchone()[0],0)
                self.assertEqual(c.execute('SELECT COUNT(*) FROM formal_inventory_observation_v1').fetchone()[0],1)
    def test_state_unavailable_or_missing_does_not_promote_current_or_block_B(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as d:
            folder=backup.private(Path(d)/'formal-v2');missing=Path(d)/'daily-runs.sqlite'
            expected=CurrentInventory('PRIVATE_CURRENT_PRODUCT',now,(),(('G18','MISSING_COMPLETE_ACTUAL_SCOPE'),))
            with patch('src.production.integration.current_inventory_producer.produce_actual_current_inventory',return_value=expected):
                b=production_current(folder,assets=('G18',),analysis_at=now,state_db=missing)
            self.assertFalse(b.serialized()['formal_A_board_complete']);self.assertFalse(missing.exists())
            # Even a caller/fixture's alleged evaluation cannot bypass the
            # absence of actual continuity state. No actual authority granted.
            with patch('src.production.integration.current_inventory_producer.produce_actual_current_inventory',return_value=CurrentInventory('PRIVATE_CURRENT_PRODUCT',now,(object(),),())):
                b=production_current(folder,assets=('G18',),analysis_at=now)
            self.assertEqual(b.diagnostics['reason'],'FORMAL_A_CURRENT_EVENT_STATE_REQUIRED')
