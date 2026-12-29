"""Fixed synthetic weekly execution evidence; no tuning/search for positives."""
import unittest
import pandas as pd
from tests import test_hybrid_higher_context as higher_fixture
from tests import test_hybrid_current_kernel as pa_fixture
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_weekly_independent_pa import evaluate
from src.research_simplified.hybrid_stage_score_v12 import assess_detail


def inputs(f):
    cap = (f.index[-1]+pd.Timedelta(days=1,minutes=5)).isoformat()
    return dict(asset='SYNTHETIC_W1_PA',period='D1',frame=f,
                frame_sha256=_frame_digest(f)[1],captured_at=cap,
                scope_start=f.index[0].date().isoformat(),
                scope_upper=f.index[-1].date().isoformat(),
                invalid_labels=[],receipt_sha256s=['a'*64]),dict(
                asset='SYNTHETIC_W1_PA',instrument='SYNTHETIC_W1_PA',
                source='SYNTHETIC_FIXTURE',execution_capture_at=cap,analysis_at=cap,
                synthetic=True,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')


class IndependentW1(unittest.TestCase):
    def test_existing_long_calendar_fixture(self):
        d,k=inputs(higher_fixture.TestHigher().fixture())
        summary,rows=evaluate(d,**k)
        print('FIXED_LONG_CALENDAR',summary['full_contiguous_groups'],summary['status'],
              summary.get('standard_shapes'),len(rows))
        self.assertEqual(summary['execution_period'],'W1')
        self.assertEqual(summary['last_complete_group'],'2025-02-09')
        self.assertFalse(summary['formal_history_count_only'])
        self.assertEqual(summary['formal_prior_required'],156)
        self.assertEqual(summary['M5'],'LOCKED')
        self.assertEqual(summary['candidate_count'],0)
        self.assertEqual(rows,[])
        self.assertEqual(summary['status'],'COMPLETE_NO_CURRENT_W1_PA_SHAPE')
        self.assertEqual(summary['full_contiguous_groups'],110)

    def test_existing_fixed_pa_waveform_exact_week_encoding(self):
        f=pa_fixture.TestKernel().fixture()
        # Fixed prior unit observation, no newly chosen OHLC values.
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        rows=[]
        for v in f.itertuples():
            rows.append((v.open,v.high,v.low,v.close,True))
            rows.extend([(v.close,v.close,v.close,v.close,True)]*6)
        d,k=inputs(pd.DataFrame(rows,index=pd.date_range('2020-01-06',periods=len(rows),tz='UTC'),columns=f.columns))
        summary,details=evaluate(d,**k)
        actual_scores=[assess_detail(x) for x in details]
        print('FIXED_WEEK_ENCODING',summary['full_contiguous_groups'],summary['status'],
              summary.get('standard_shapes'),len(details),summary.get('counts'),
              [x['score_lower'] for x in actual_scores])
        self.assertEqual(summary['full_contiguous_groups'],250)
        self.assertTrue(summary['formal_history_count_only'])
        self.assertEqual(summary['standard_shapes'],1)
        self.assertEqual(summary['status'],'COMPLETE_CURRENT_W1_PA')
        self.assertEqual(summary['counts'],{'SAME_PRIOR_CURRENT_ROLE':9})
        self.assertEqual(len(details),9)
        self.assertEqual(len({d['candidate_id'] for d in details}),9)
        self.assertEqual({s['score_lower'] for s in actual_scores},{66.4})
        self.assertFalse(any(s['display_eligible'] for s in actual_scores))
        for x in details:
            self.assertEqual((x['execution_period'],x['origin_period']),('W1','W1'))
            self.assertEqual(x['pattern'],'PINBAR')
            self.assertEqual(x['weekly_independent_receipt']['prior_complete_weeks'],249)
            self.assertTrue(x['weekly_independent_receipt']['formal_history_count_only'])
            self.assertIsNone(x['formal_trade_eligible'])
            self.assertIsNone(x['reference_RR'])
            self.assertIsNone(x['actual_capture_at'])
            self.assertIsNone(x['actual_stop'])
            self.assertFalse(x['actual_order'])
            self.assertEqual(x['display_threshold'],70)
            self.assertEqual(x['lane'],'SYNTHETIC_ONLY')
            self.assertTrue(x['conditional_reference']['nominal_protection_valid'])
            self.assertFalse(x['conditional_reference']['score_authority'])
            self.assertEqual({p['path'] for p in x['conditional_plan']['reference_entry_paths']},{'E2','E5','E6','E7'})

    def test_elapsed_adverse_close_rejects_dynamic_long_without_shape_replay(self):
        f=pa_fixture.TestKernel().fixture()
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        rows=[]
        for v in f.itertuples():
            rows.append((v.open,v.high,v.low,v.close,True));rows.extend([(v.close,v.close,v.close,v.close,True)]*6)
        x=pd.DataFrame(rows,index=pd.date_range('2020-01-06',periods=len(rows),tz='UTC'),columns=f.columns)
        # Explicit negative control after the already fixed complete W1
        # shape: adverse D1 close in an unfinished week, not price tuning.
        x.loc[x.index[-1]+pd.Timedelta(days=1)]=[90.,90.,90.,90.,True]
        d,k=inputs(x)
        summary,details=evaluate(d,include_dynamic=True,**k)
        self.assertEqual(summary['standard_shapes'],1)
        self.assertEqual(summary['elapsed_daily_closes'],1)
        self.assertGreater(summary['counts']['ROLE_ADVERSE_CLOSE'],0)
        self.assertFalse(any(v['direction']=='long'for v in details))

    def test_missing_current_group_and_source_tamper(self):
        f=higher_fixture.TestHigher().fixture().drop(pd.Timestamp('2025-02-09',tz='UTC'))
        d,k=inputs(f)
        self.assertEqual(evaluate(d,**k)[0]['status'],'INSUFFICIENT_CONTIGUOUS_W1_GROUPS')
        d,k=inputs(higher_fixture.TestHigher().fixture().drop(pd.Timestamp('2025-02-10',tz='UTC')))
        self.assertEqual(evaluate(d,**k)[0]['status'],'ELAPSED_D1_CONTINUITY_UNPROVED')
        d,k=inputs(higher_fixture.TestHigher().fixture());d['frame_sha256']='bad'
        with self.assertRaisesRegex(ValueError,'SOURCE_FRAME_CAPTURE'):
            evaluate(d,**k)
        d,k=inputs(higher_fixture.TestHigher().fixture());k['synthetic']=False
        self.assertEqual(evaluate(d,**k)[0]['status'],'NOT_RUN_REAL_W1_EXECUTION_ADMISSION_UNPROVED')


if __name__=='__main__':unittest.main()

class IndependentWeeklyReport(unittest.TestCase):
    def test_owner_w1_pa_through_existing_chinese_report(self):
        import tempfile,json
        from pathlib import Path
        from unittest.mock import patch
        from src.research_simplified import hybrid_owner_scan as scan,hybrid_phase_paired_report as report
        from src.research_simplified.hybrid_stage_score_v12 import DEFINITION_SHA256
        f=pa_fixture.TestKernel().fixture();f.iloc[-1]=[100.,100.3,97.,100.1,True]
        rows=[]
        for v in f.itertuples():
            rows.append((v.open,v.high,v.low,v.close,True));rows.extend([(v.close,v.close,v.close,v.close,True)]*6)
        d,_=inputs(pd.DataFrame(rows,index=pd.date_range('2020-01-06',periods=len(rows),tz='UTC'),columns=f.columns));d['asset']='G18'
        with patch.object(scan,'_read',return_value=(d['frame'].iloc[-250:],d['captured_at'],.01,1,None,d))as reader:
            result=scan.run_synthetic_weekly_owner(Path('/unused'),'G18')
        reader.assert_called_once()
        ds=result['candidate_details']['candidates']
        self.assertEqual(len(ds),15)
        dynamic=[x for x in ds if x['position_type'] in ('trendline','channel')]
        self.assertEqual(len(dynamic),6)
        self.assertEqual({m:sum(x['position_type']==m for x in dynamic) for m in ('trendline','channel')},{'trendline':3,'channel':3})
        self.assertEqual(len({x['physical_id']for x in ds}),15)
        for x in dynamic:
            wr=x['weekly_independent_receipt']
            self.assertEqual(wr['prior_role']['model_identity'],wr['current_role']['model_identity'])
            self.assertEqual(wr['prior_role']['recognition_end'],wr['current_role']['recognition_end'])
            self.assertNotEqual(wr['prior_role']['model']['recognition_sha256'],wr['current_role']['model']['recognition_sha256'])
            self.assertTrue(set(wr['prior_role']['nested_proof']['nested_reaction_ids'])<=set(wr['current_role']['nested_proof']['nested_reaction_ids']))
            self.assertEqual(wr['signal_projected_bounds'][-1],tuple(x['layout_geometry_bounds']))
            self.assertIsNone(x['formal_trade_eligible'])
            self.assertIsNone(x['reference_RR'])
            self.assertTrue(x['conditional_reference']['future_projection_must_be_rechecked'])
            self.assertIn('W1_DYNAMIC_ROLE_REPROJECT_BEFORE_FUTURE_LAYOUT',x['risk'])
        # Alter one retained projection proof but reseal the outer handoff;
        # independent dynamic evidence must remain bound at report ingress.
        from copy import deepcopy
        from src.collectors import hybrid_twelve_owner as owner
        from src.research_simplified.hybrid_private_report import _scope_from_owner
        bad=deepcopy(result)
        rec=next(x for x in bad['candidate_details']['candidates']if x['position_type']=='trendline')
        rec['projection_model']['slope']+=1
        bad['candidate_details']['candidate_details_sha256']=owner._digest(bad['candidate_details']['candidates'])
        with self.assertRaisesRegex(ValueError,'REPORT_WEEKLY_DYNAMIC_PA_EVIDENCE'):
            _scope_from_owner(bad,synthetic=True)
        from src.research_simplified.hybrid_math import digest
        forged=deepcopy(result)
        record=forged['candidate_details']['candidates'][0]
        wr=record['weekly_known_role_path_reference']
        wr['paths'][0]['gross_scenario_RR']=2.0
        wr['reference_sha256']=digest({k:v for k,v in wr.items()if k!='reference_sha256'})
        forged['candidate_details']['candidate_details_sha256']=owner._digest(forged['candidate_details']['candidates'])
        with self.assertRaisesRegex(ValueError,'REPORT_WEEKLY_REFERENCE_UNKNOWN_NOT_TARGET'):
            _scope_from_owner(forged,synthetic=True)
        # Forge an internally consistent positive RR from a non-retained edge.
        # Arithmetic and resealed candidate hash alone must not admit it.
        forged=deepcopy(result)
        record=forged['candidate_details']['candidates'][0]
        ref=record['weekly_known_role_path_reference'];p=ref['paths'][0];sign=1 if record['direction']=='long' else -1
        target=p['reference_entry']+sign*p['risk_distance']*2
        from src.production.costs import gross_rr
        p.update(status='CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED',known_subset_buffered_target=target,
                 gross_scenario_RR=gross_rr(p['reference_entry'],p['reference_stop'],target,record['direction']),nearest_role_proof_id='a'*64)
        ref['reference_sha256']=digest({k:v for k,v in ref.items() if k!='reference_sha256'})
        forged['candidate_details']['candidate_details_sha256']=owner._digest(forged['candidate_details']['candidates'])
        with self.assertRaisesRegex(ValueError,'REPORT_WEEKLY_PATH_REFERENCE'):
            _scope_from_owner(forged,synthetic=True)
        self.assertEqual(result['weekly_independent']['known_role_subset_counts'],
                         {'horizontal':15,'trendline':6,'channel':6})
        self.assertEqual(result['weekly_independent']['conditional_reference_path_counts'],
                         {'NO_KNOWN_ROLE_EDGE_WITHIN_4ATR':60})
        paths=[p for d in ds for p in d['weekly_known_role_path_reference']['paths']]
        self.assertEqual(len(paths),60)
        self.assertTrue(all(p['risk_distance']>0 and p['gross_scenario_RR']is None
            and p['known_subset_buffered_target']is None for p in paths))
        self.assertTrue(all(d['weekly_known_role_path_reference']['geometry_scope']=='W1_EXACT_COMPLETED_WEEK_KNOWN_ROLE_SUBSET_ONLY'
            and d['weekly_known_role_path_reference']['global_first_obstacle']is None
            and d['weekly_known_role_path_reference']['net_RR']is None
            and d['weekly_known_role_path_reference']['raw_geometry_universe_complete']is False
            and d['weekly_known_role_path_reference']['score_authority']is False for d in ds))
        print('W1_CONDITIONAL_PATHS',len(paths),result['weekly_independent']['known_role_subset_counts'],
              result['weekly_independent']['conditional_reference_path_counts'])
        print('W1_DYNAMIC_PA', {m:sum(x['position_type']==m for x in dynamic) for m in ('trendline','channel')},
              [assess_detail(x)['score_lower']for x in dynamic])
        with tempfile.TemporaryDirectory()as tmp:
            p=Path(tmp)/'out';report.write_same_process([result],p,synthetic=True,model_definition_sha=DEFINITION_SHA256)
            self.assertEqual((p/'paired-report.zh.html').read_text().count('W1 PA E1信号收盘锚定局部条件目标'),15)
            r=json.loads((p/'paired-report.json').read_text())
            self.assertEqual(len(r['pair_rows']),15)
            self.assertTrue(all(v['period']=='W1'and v['strategy']=='PA' for v in r['pair_rows']))
            self.assertEqual({v['new']['score_lower']for v in r['pair_rows']},{66.4})
            self.assertEqual(r['pool_coverage']['global']['computed_strategy_cells'],1)
            self.assertEqual(r['pool_coverage']['etf']['coverage'],'NOT_RUN')
            self.assertTrue(all(v['detail']['reference_RR'] is None for v in r['pair_rows']))
            self.assertTrue(all(len(v['detail']['weekly_known_role_path_reference']['paths'])==4
                                for v in r['pair_rows']))
            print('W1_INDEPENDENT_OWNER_REPORT',len(r['pair_rows']),[x['new']['score_lower']for x in r['pair_rows']],len(r['boards']['new']['global']),r['pool_coverage']['etf']['coverage'])
