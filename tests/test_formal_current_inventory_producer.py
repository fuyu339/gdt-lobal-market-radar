"""Real original runner and private current entry controls, synthetic only."""
from dataclasses import replace
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from hashlib import sha256
import json
import pandas as pd
from src.production.integration import current_inventory_producer as p,runner
from src.production.integration import formal_v2_transport as transport
from src.production.integration.pa_adapter import historical_prefix_digests
from src.research_simplified import hybrid_personal_formal_v2 as formal,hybrid_simple_backup as backup
from tests.test_hybrid_personal_formal_v2_daily import staged_fixture
from tests.test_formal_v2_transport import pa_packet,raw

class CurrentInventoryProducer(TestCase):
    def test_no_current_registration_no_loading_and_synthetic_packet_rejected(self):
        now=datetime.now(timezone.utc)
        with TemporaryDirectory() as d:
            root=Path(d);store=backup.LocalStore(root/'store');staged_fixture(root,store)
            state=backup.private(root/'state')
            with formal.stage_store(state,store) as (status,folder):
                self.assertEqual(status,'FORMAL_V2_INPUT_MATERIALIZED_NOT_ADMITTED')
                with patch.object(transport,'load_actual_evidence') as loader:
                    b=p.produce_actual_current_inventory(folder,assets=('G18',),analysis_at=now)
                    loader.assert_not_called()
                    frozen=p.produce_actual_current_inventory(folder,assets=('G30',),analysis_at=now)
                    self.assertEqual(frozen.producer_blockers,(('G30','FORMAL_A_AUTHORIZED_SCOPE_INVALID_OR_FROZEN'),));loader.assert_not_called()
                self.assertEqual(b.evaluations,());self.assertEqual(b.producer_blockers,(('G18','FORMAL_A_CURRENT_TRUST_NOT_REGISTERED'),))
                from src.research_simplified import hybrid_personal_formal_a_board as board
                current=board.production_current(folder,assets=('G18',),analysis_at=now)
                self.assertFalse(current.serialized()['formal_A_board_complete'])
                self.assertEqual(current.diagnostics['reason_counts'],{'FORMAL_A_CURRENT_TRUST_NOT_REGISTERED':1})
            # Independent current trust does not grant source or authorize synthetic.
            source=backup.private(root/'fixture-source')
            fresh=b'NOT_ACTUAL_CURRENT_REVIEW'
            backup.write(source/'freshness-G18.json',fresh)
            manifest=json.loads(store.get(formal.MANIFEST_NAME))
            manifest['files']['freshness-G18.json']=backup.files_for(source/'freshness-G18.json',store)
            # Use a fresh local store of the same fixture to avoid overwriting
            # any immutable test objects; only existing fixture bytes are copied.
            newstore=backup.LocalStore(root/'newstore')
            m={'schema':formal.SCHEMA,'files':{n:backup.files_for(source/n,newstore) for n in manifest['files']}}
            newstore.put(formal.MANIFEST_NAME,backup.canonical(m));newstore.put(formal.TRUST_NAME,store.get(formal.TRUST_NAME))
            newstore.put(formal.CURRENT_TRUST_NAME,backup.canonical({'schema':p.SCHEMA,'assets':{'G18':{'file':'freshness-G18.json','sha256':sha256(fresh).hexdigest()}}}))
            with formal.stage_store(state,newstore) as (status,folder):
                self.assertEqual(status,'FORMAL_V2_INPUT_MATERIALIZED_NOT_ADMITTED')
                self.assertTrue((folder/p.TRUST).is_file())
                b=p.produce_actual_current_inventory(folder,assets=('G18',),analysis_at=now)
                self.assertEqual(b.evaluations,());self.assertEqual(b.producer_blockers,(('G18','FORMAL_A_CURRENT_REQUEST_GROUP_EMPTY'),))
            self.assertFalse(folder.exists())
    def test_typed_complete_synthetic_runner_same_pipeline_and_actual_blocked(self):
        from tests.test_production_pa_daily_typed_archive import PADailyTypedArchive
        frames,asset,cutoff,ctx,_=PADailyTypedArchive().fixture()
        pa=ctx.pa_inventory
        # Complete isolated G no-signal inventory, only for original synthetic
        # fixture. Actual producer never constructs a no-signal seed itself.
        g=runner.CandidateInventory('G',asset['instrument_id'],pa.snapshot_id,cutoff,pa.rules_hash,
            'synthetic_only_empty_G',historical_prefix_digests(frames,cutoff),tuple(asset['required_execution']),(),True,True,True)
        ctx=replace(ctx,g_inventory=g)
        group=p._Group(asset,pa.snapshot_id,pa.rules_hash,p._clock(cutoff),frames['D1'].index[-1],(),None,frames)
        got=p._run_verified(group,ctx,synthetic=True)
        self.assertFalse(got.current_market_verified)
        self.assertTrue(got.runtime['synthetic_fixture']);self.assertEqual(got.runtime['status'],'COMPLETED')
        self.assertTrue(got.runtime['asset_decision']['eligible'])
        self.assertFalse(got.runtime['formal_rr_evidence_summary']['actual_trade_qualification_granted'])
        print('COMPLETE_SYNTHETIC_ORIGINAL_RUNNER',got.runtime['asset_decision']['rank_score'],'NOT_ACTUAL')
        with self.assertRaisesRegex(ValueError,'FORMAL_A_CURRENT_ORIGINAL_RUNNER_INCOMPLETE'):p._run_verified(group,ctx)
        with self.assertRaisesRegex(ValueError,'FORMAL_A_CURRENT_VERIFIED_CONTEXT_REQUIRED'):p._run_verified(group,{'complete':True},synthetic=True)
    def test_group_separates_logical_physical_snapshot_and_common_market_prefix(self):
        packet,frames,asset=pa_packet();e=transport.materialize_synthetic(raw(packet),frames,asset)
        # Group binding math only. This fixture cannot enter the actual
        # source/rights verifier or be supplied as actual through loader.
        logical='synthetic-logical-audit';physical='synthetic-physical-source'
        d1=pd.Timestamp(frames['D1'].index[-1]);later=d1+pd.Timedelta(hours=4)
        fr={k:f.copy() for k,f in frames.items()}
        newer=fr['H4'].loc[fr['H4'].index<=d1].copy()
        newer.loc[later]=newer.iloc[-1]
        fr['H4']=newer
        now=later+pd.Timedelta(minutes=10)
        u=replace(e.universe,root=replace(e.universe.root,lane='ACTUAL_REVIEW_ONLY',snapshot_id=logical))
        newest=replace(e,synthetic=False,universe=u,current_source_snapshot_id=physical,as_of=now,frames=fr)
        earlier=replace(newest,frames={tf:f.loc[f.index<=d1] for tf,f in fr.items()})
        group=p._group((earlier,newest),p._clock(now))
        self.assertEqual(group.snapshot_id,logical);self.assertEqual(group.source_snapshot_id,physical)
        self.assertEqual(group.market_as_of,later);self.assertEqual(p._market(newest),later)
        self.assertEqual(group.frames['H4'].index[-1],later)
        conflicting=replace(newest,universe=replace(u,root=replace(u.root,snapshot_id='another-logical')))
        with self.assertRaisesRegex(ValueError,'FORMAL_A_CURRENT_REQUEST_GROUP_CONFLICT'):p._group((newest,conflicting),p._clock(now))

    def test_stale_group_bad_freshness_pin_and_missing_history_do_not_run(self):
        packet,frames,asset=pa_packet()
        e=transport.materialize_synthetic(raw(packet),frames,asset)
        # Negative unit: explicitly construct impossible actual-tagged fixture,
        # but with a different decision. No actual typed loader accepts it.
        ev=replace(e,synthetic=False,universe=replace(e.universe,root=replace(e.universe.root,lane='ACTUAL_REVIEW_ONLY')))
        now=p._decision(ev)+timedelta(days=1)
        with self.assertRaisesRegex(ValueError,'FORMAL_A_CURRENT_REQUEST_GROUP_CONFLICT'):p._group((ev,),now)
        with TemporaryDirectory() as d:
            root=Path(d);f=root/'freshness-G18.json';backup.write(f,b'BAD')
            group=p._Group(asset,'not_authority','1'*64,now,frames['D1'].index[-1],(),None,frames)
            with self.assertRaisesRegex(ValueError,'FORMAL_A_CURRENT_FRESHNESS_PIN_MISMATCH'):p._freshness(group,root,{'file':f.name,'sha256':'0'*64})
            with self.assertRaisesRegex(ValueError,'FORMAL_A_HISTORICAL_CATALOG_CLOCKS_INCOMPLETE'):p._catalog_clocks(group)
