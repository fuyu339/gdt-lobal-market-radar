"""Actual ordinary LocalStore backup/hydration with new event-state tables, synthetic only."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import json,shutil,sqlite3,tempfile,unittest
from contextlib import closing
from unittest.mock import patch
from src.production.lifecycle import formal_current_inventory_state as state
from src.research_simplified import hybrid_simple_backup as backup,hybrid_personal_formal_a_board as board
from tests.test_formal_current_inventory_state import born,next_day

DATA='current-product.sqlite';EXTRA=('personal-quota.sqlite','daily-runs.sqlite')

def inspect(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        return {'runs':db.execute('SELECT * FROM runs ORDER BY day').fetchall(),
                'checkpoints':db.execute('SELECT lane,instrument_id,decision_at,payload_sha256 FROM formal_inventory_checkpoint_v1 ORDER BY lane,instrument_id,decision_at').fetchall(),
                'observations':db.execute('SELECT lane,instrument_id,decision_at,status,retained_head_sha256 FROM formal_inventory_observation_v1 ORDER BY lane,instrument_id,decision_at,status').fetchall()}

class FormalStateBackupGenerations(unittest.TestCase):
    def test_actual_backup_pull_hydrate_and_copy_preserve_event_state(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as td:
            root=Path(td);cloud=backup.private(root/'cloud');data=backup.private(cloud/'data');reports=backup.private(cloud/'reports');store=backup.LocalStore(root/'store');mac=backup.private(root/'mac');review=backup.private(root/'no-registered-evidence')
            for n in (DATA,*EXTRA):
                p=data/n
                with closing(sqlite3.connect(p))as c:
                    if n==EXTRA[-1]:c.execute('CREATE TABLE runs(day TEXT PRIMARY KEY,status TEXT NOT NULL)');c.execute('INSERT INTO runs VALUES(?,?)',(backup.day(),'READY_WITH_REPORT'))
                    else:c.execute('CREATE TABLE fixture(v)');c.execute('INSERT INTO fixture VALUES(1)')
                    c.commit()
                p.chmod(0o600)
            db=data/EXTRA[-1];stamp=datetime.now(timezone.utc)-timedelta(minutes=2)
            # New formal state tables populated only through actual original
            # lifecycle synthetic rehearsal; no market source authority.
            e=born();r=state.rehearse_checkpoint(db,{'D1':e},asset='SYNTHETIC',snapshot='fixture-1',decision=e['cutoff'],market=e['cutoff']);self.assertEqual(r['status'],'SYNTHETIC_EVENT_STATE_CHECKPOINTED')
            # Model a detached/ineligible historical seed traversing backup.
            # Direct fixture DB insertion never represents an actual producer
            # receipt; actual current read must remain unverified before and after restore.
            with closing(sqlite3.connect(db))as c:
                p=json.loads(c.execute('SELECT payload FROM formal_inventory_checkpoint_v1').fetchone()[0]);p.update(lane=state.ACTUAL,instrument_id='G18');raw=state.canonical(p).decode();c.execute('INSERT INTO formal_inventory_checkpoint_v1 VALUES(?,?,?,?,?)',(state.ACTUAL,'G18',p['decision_at'],raw,state.digest(p)));c.commit()
            b=board.production_current(review,assets=('G18',),analysis_at=stamp,state_db=db);self.assertFalse(b.serialized()['formal_A_board_complete'])
            self.assertEqual(b.diagnostics['event_state_checkpoint']['checkpoint_count'],0)
            first_rows=inspect(db);self.assertEqual(len(first_rows['checkpoints']),2);self.assertEqual(len(first_rows['observations']),2)
            report=reports/'fixture.run-summary.json';backup.write(report,backup.canonical({'day':backup.day(),'status':'PRIVATE_REPORT_READY','M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY'}))
            one=backup.publish(cloud,store,DATA,[report],EXTRA);self.assertEqual(one['status'],'PRIVATE_BACKUP_OK');old_entry=backup.latest(store,DATA)
            self.assertEqual(backup.pull(mac,store,DATA)['status'],'MAC_DAILY_BACKUP_OK')
            marker=next((mac/'backups').glob('day-*.json'));m1=json.loads(marker.read_bytes());old_snapshot=mac/'backups'/m1['directory']/EXTRA[-1];old_hash=backup.digest(old_snapshot);self.assertEqual(inspect(old_snapshot),first_rows)
            fresh1=backup.private(root/'fresh-1');self.assertEqual(backup.hydrate(fresh1,store,DATA,EXTRA)['status'],'CLOUD_HYDRATE_OK');self.assertEqual(inspect(fresh1/'data'/EXTRA[-1]),first_rows)
            self.assertFalse(state.load_seed_reference(fresh1/'data'/EXTRA[-1],'G18')['current_verified'])
            # Second generation: an incomplete new replay preserves older
            # trusted synthetic head; subsequent new complete synthetic replay
            # retains old terminal history. Actual source remains unregistered.
            e2=next_day();broken=next_day();del broken['steps'][4]
            self.assertEqual(state.rehearse_checkpoint(db,{'D1':broken},asset='SYNTHETIC',snapshot='fixture-partial',decision=broken['cutoff'],market=broken['cutoff'])['status'],'SYNTHETIC_STATE_UNKNOWN_PRIOR_PRESERVED')
            self.assertEqual(state.rehearse_checkpoint(db,{'D1':e2},asset='SYNTHETIC',snapshot='fixture-2',decision=e2['cutoff'],market=e2['cutoff'])['status'],'SYNTHETIC_EVENT_STATE_CHECKPOINTED')
            b2=board.production_current(review,assets=('G18',),analysis_at=stamp+timedelta(minutes=1),state_db=db);self.assertFalse(b2.serialized()['formal_A_board_complete']);self.assertEqual(b2.diagnostics['event_state_checkpoint']['checkpoint_count'],0)
            second_rows=inspect(db);self.assertEqual(len(second_rows['checkpoints']),3);self.assertEqual(len(second_rows['observations']),5);self.assertEqual(first_rows['runs'],second_rows['runs'])
            two=backup.publish(cloud,store,DATA,[report],EXTRA);self.assertNotEqual(one['manifest'],two['manifest']);self.assertEqual(backup.pull(mac,store,DATA)['status'],'MAC_DAILY_BACKUP_OK')
            m2=json.loads(marker.read_bytes());self.assertEqual(m2['manifest'],two['manifest']);snap=mac/'backups'/m2['directory']/EXTRA[-1];snap_hash=backup.digest(snap);self.assertEqual(snap_hash,m2['hashes'][EXTRA[-1]]);self.assertEqual(inspect(snap),second_rows);self.assertEqual(backup.digest(old_snapshot),old_hash)
            empty=backup.private(root/'fresh-2');self.assertEqual(backup.hydrate(empty,store,DATA,EXTRA)['status'],'CLOUD_HYDRATE_OK');restored=empty/'data'/EXTRA[-1];self.assertEqual(backup.digest(restored),snap_hash);self.assertEqual(inspect(restored),second_rows)
            seed=state.load_seed_reference(restored,'G18');self.assertEqual(seed['status'],'FORMAL_STATE_PRIOR_CHECKPOINT_NEEDS_INDEPENDENT_REPLAY');self.assertFalse(seed['current_verified'])
            # Stale remote listing of the old valid generation must not erase
            # the newer verified Mac generation or replace valid cloud DB.
            with patch.object(backup,'latest',return_value=old_entry):
                with self.assertRaisesRegex(ValueError,'CLOUD_GENERATION_REGRESSED_OR_CONFLICT'):backup.pull(mac,store,DATA)
                self.assertEqual(backup.hydrate(empty,store,DATA,EXTRA)['status'],'EXISTING_DB_VALID')
            self.assertEqual(json.loads(marker.read_bytes()),m2);self.assertEqual(backup.digest(restored),snap_hash);self.assertEqual(backup.digest(snap),snap_hash)
            # Exactly copy to a new private Mac-like temp area, run actual
            # producer missing scope. New observation on copy only, original
            # valid backup and two old generations untouched.
            copy_dir=backup.private(root/'mac-isolated-copy');copy=copy_dir/EXTRA[-1];shutil.copyfile(snap,copy);copy.chmod(0o600);self.assertEqual(backup.digest(copy),snap_hash)
            bc=board.production_current(review,assets=('G18',),analysis_at=stamp+timedelta(seconds=90),state_db=copy);self.assertFalse(bc.serialized()['formal_A_board_complete']);self.assertEqual(bc.diagnostics['event_state_checkpoint']['checkpoint_count'],0)
            self.assertEqual(len(inspect(copy)['observations']),6);self.assertEqual(backup.digest(snap),snap_hash);self.assertEqual(backup.digest(old_snapshot),old_hash);self.assertEqual(json.loads(marker.read_bytes()),m2)
            self.assertFalse(state.load_seed_reference(copy,'G18')['current_verified']);self.assertEqual(inspect(copy)['checkpoints'],second_rows['checkpoints'])
            print('FORMAL_STATE_BACKUP_GENERATIONS',len(first_rows['checkpoints']),len(second_rows['checkpoints']),len(second_rows['observations']),'MAC_COPY_OBSERVATIONS',len(inspect(copy)['observations']),'ACTUAL_A_FALSE')
