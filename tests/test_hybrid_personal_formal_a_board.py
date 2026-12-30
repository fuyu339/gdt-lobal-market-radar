"""Synthetic control of the complete-current consumer, not actual A proof."""
from datetime import datetime,timezone,timedelta
from dataclasses import replace
import unittest,tempfile
from pathlib import Path
from src.collectors.hybrid_personal_catalog import rows as roster_rows
from src.research_simplified import hybrid_personal_formal_a_board as board,hybrid_phase_paired_report as report
from tests.test_production_decisions import plan

NOW=datetime(2026,12,30,12,tzinfo=timezone.utc)
def fixture():
    results=[]
    for base in roster_rows():
        aid=base['instrument_id'];asset={**base,'snapshot_id':'synthetic:'+aid,'quality_grade':'A','checks_passed':5,
             'avg_turnover_20_cny':60_000_000,'tradable_scale_verified':True,'historical_rules_verified':True,'availability_verified':True}
        paths=[]
        def add(method,direction,score):
            paths.append(plan(method,score,direction,instrument_id=aid,symbol=asset['symbol'],snapshot_id=asset['snapshot_id'],
                synthetic_fixture=True,path_id=method+direction,event_id=aid+method+direction,stop_distance_d1_atr=2,
                timeframe=asset['required_execution'][0]))
        if aid in ('G18','G20','G21','G22'):
            add('PA','long',90)
        if aid=='G18':
            add('G','short',95) # same-timeframe overlapping direction conflict
        if aid in ('A01','A02','A03','A04','A06'):
            add('PA','long',90)
        r={'instrument_id':aid,'snapshot_id':asset['snapshot_id'],'synthetic_fixture':True,'status':'COMPLETED','formal_plans':paths,
           **{m+'_analysis_completed':True for m in ('pa','g')},
           **{m+'_status':'ELIGIBLE' if any(p['method']==m.upper() for p in paths) else 'NO_SIGNAL' for m in ('pa','g')}}
        results.append(board.CurrentAssetEvaluation(asset,asset['snapshot_id'],NOW,NOW-timedelta(hours=1),False,r))
    return board.CurrentInventory('SYNTHETIC_ONLY',NOW,tuple(results))

class FormalAConsumer(unittest.TestCase):
    def test_full_synthetic_rank_conflict_and_original_correlation_caps(self):
        r=board._consume(fixture(),NOW,synthetic=True)
        self.assertEqual(r.pools['global']['status'],'SYNTHETIC_RANKING_REHEARSAL_ONLY')
        self.assertEqual(r.pools['etf']['status'],'SYNTHETIC_RANKING_REHEARSAL_ONLY')
        g=r.pools['global']['synthetic_entries'];e=r.pools['etf']['synthetic_entries']
        self.assertEqual([x['instrument_id'] for x in g],['G20','G21'])
        self.assertNotIn('G18',[x['instrument_id'] for x in g])
        self.assertEqual(len(e),3)
        self.assertTrue(any(x['reason']=='CORRELATION_LIMIT' for x in r.pools['global']['excluded']))
        self.assertTrue(any(x['reason']=='CORRELATION_LIMIT' for x in r.pools['etf']['excluded']))
        self.assertFalse(r.serialized()['formal_A_board_complete'])
        self.assertIsNone(r.actual_pool('global'))
        print('SYNTHETIC_ONLY complete scope ranked',len(g),len(e),'formal actual false')
    def test_missing_asset_stale_scope_and_synthetic_or_unresolved_rejection(self):
        f=fixture()
        missing=replace(f,evaluations=tuple(x for x in f.evaluations if x.asset['instrument_id']!='R08'))
        r=board._consume(missing,NOW,synthetic=True);self.assertEqual(r.pools['global']['status'],'NOT_RUN_EVIDENCE_INCOMPLETE')
        self.assertIsNone(r.pools['global']['entries']);self.assertEqual(r.pools['etf']['status'],'SYNTHETIC_RANKING_REHEARSAL_ONLY')
        old=replace(f.evaluations[0],decision_at=NOW-timedelta(days=1))
        r=board._consume(replace(f,evaluations=(old,*f.evaluations[1:])),NOW,synthetic=True)
        self.assertEqual(r.pools['global']['status'],'NOT_RUN_EVIDENCE_INCOMPLETE')
        rr=board._consume(f,NOW) # typed synthetic producer cannot cross lanes
        self.assertFalse(rr.serialized()['formal_A_board_complete'])
        item=next(x for x in f.evaluations if x.asset['instrument_id']=='G20')
        bad=dict(item.runtime);p=dict(bad['formal_plans'][0],cost_verified=None);bad['formal_plans']=[p]
        revised=replace(f,evaluations=tuple(replace(x,runtime=bad) if x is item else x for x in f.evaluations))
        self.assertEqual(board._consume(revised,NOW,synthetic=True).pools['global']['status'],'NOT_RUN_EVIDENCE_INCOMPLETE')
    def test_actual_consumer_checks_exact_current_plan_clock_not_just_source_flag(self):
        f=fixture();item=next(x for x in f.evaluations if x.asset['instrument_id']=='G20')
        base=next(x for x in roster_rows() if x['instrument_id']=='G20')
        p=dict(item.runtime['formal_plans'][0],synthetic_fixture=False,analysis_cutoff=(NOW-timedelta(days=1)).isoformat())
        # Simulate future producer contract only for a negative unit. Source
        # fields here are synthetic, never admitted by production_current.
        r=dict(item.runtime,synthetic_fixture=False,formal_plans=[p],formal_replay_verified=True,
               independent_runtime_inventory={'formal_replay_verified':True,'live_inventory_ready':True},
               causal_replay={'status':'COMPLETED'},stages={'formal_data':{'status':'COMPLETED'}})
        with self.assertRaisesRegex(ValueError,'FORMAL_A_PLAN_NOT_CURRENT_DECISION'):
            board._assess(replace(item,runtime=r,current_market_verified=True),base,NOW,False)

    def test_path_only_disk_result_never_promotes_and_B_unchanged(self):
        d={'lane':'PRIVATE_CURRENT_PRODUCT','formal_v2_execution':{'lane':'PRIVATE_CURRENT_PRODUCT','formal_path_results':[{'pool':'global','evidence':{'formal_net_RR':5}}]},
           'formal_A_board':{'formal_A_board_complete':True,'pools':{'global':{'status':'CURRENT_FORMAL_A_COMPLETE','entries':[]}}},
           'pool_coverage':{'global':{'ranking_status':'PARTIAL_SCOPE_ONLY','coverage':'PARTIAL'},'etf':{'ranking_status':'NOT_RUN','coverage':'NOT_RUN'}},
           'boards':{'new':{'global':[{}],'etf':[]}}}
        states=report.private_board_status(d,formal_board=d['formal_A_board'])
        self.assertEqual(states['global']['A_formal']['status'],'PARTIAL_FORMAL_PATHS_NOT_UNIVERSE')
        self.assertIsNone(states['global']['A_formal']['displayed_assets'])
        self.assertEqual(states['global']['B_basic_candidate']['displayed_assets'],1)
        self.assertFalse(board._consume(d['formal_A_board'],NOW).serialized()['formal_A_board_complete'])
        with tempfile.TemporaryDirectory() as tmp:
            # Actual complete producer is still an explicit missing dependency;
            # a file, even claiming complete, never qualifies.
            Path(tmp,'inventory.json').write_text('{}')
            result=board.production_current(Path(tmp),assets=('G18',),analysis_at=NOW)
            self.assertFalse(result.serialized()['formal_A_board_complete'])
            self.assertIsNone(result.serialized()['pools']['global']['entries'])
