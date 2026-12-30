"""New PA positive all-eight source -> full private synthetic state entry."""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from tests.test_v2_genesis_pa_full_rank import fixture
from src.production.lifecycle.formal_v2_inventory_state import (
    rehearse_v2_checkpoint,load_v2_seed_reference,_head,SYNTHETIC,ACTUAL)
from src.production.lifecycle.formal_current_inventory_state import _connection

class TestPAStateEntry(TestCase):
    def test_positive_native_pa_persists_exact_current_geometry_only_synthetic(self):
        f,a,start,market,c,rules,clocks,slot,item,_,_=fixture()
        with TemporaryDirectory() as d:
            root=Path(d);root.chmod(0o700);db=root/'daily-runs.sqlite'
            with sqlite3.connect(db) as conn:conn.execute('CREATE TABLE runs(day TEXT PRIMARY KEY)')
            db.chmod(0o600)
            r=rehearse_v2_checkpoint(db,f,a,snapshot_id='fixture',cutoff=c,rules_hash=rules,
                official_inception_at=start,market_as_of=market,synthetic_snapshots=clocks,
                synthetic_pa_inputs={slot.slot_id:item})
            self.assertEqual(r['status'],'SYNTHETIC_V2_INVENTORY_CHECKPOINTED',r)
            with _connection(db)as conn:
                p,pin=_head(conn,SYNTHETIC,a['instrument_id'])
                self.assertEqual(pin,r['retained_head_sha256'])
                self.assertEqual(_head(conn,ACTUAL,a['instrument_id']),(None,None))
                pa=[x for x in p['current_geometry'].values() if x['method']=='PA']
                self.assertEqual(len(pa),1)
                self.assertEqual(pa[0]['zone']['zone_id'],slot.zone_id)
                self.assertEqual(pa[0]['pattern'],slot.rule)
                self.assertFalse(p['historical_transition_log_verified'])
            self.assertFalse(load_v2_seed_reference(db,a['instrument_id'])['current_verified'])
