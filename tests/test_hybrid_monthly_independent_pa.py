"""Exact calendar MN engineering only; existing waveform, not tuned to positives."""
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile,json
import pandas as pd
from tests import test_hybrid_higher_context as higher_fixture
from tests import test_hybrid_current_kernel as pa_fixture
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_monthly_independent_pa import evaluate
from src.research_simplified.hybrid_stage_score_v12 import assess_detail

def inputs(f):
    cap=(f.index[-1]+pd.Timedelta(days=1,minutes=5)).isoformat()
    return dict(asset='SYNTHETIC_MN_PA',period='D1',frame=f,frame_sha256=_frame_digest(f)[1],
        captured_at=cap,scope_start=f.index[0].date().isoformat(),
        scope_upper=f.index[-1].date().isoformat(),invalid_labels=[],receipt_sha256s=['a'*64]),dict(
        asset='SYNTHETIC_MN_PA',instrument='SYNTHETIC_MN_PA',source='SYNTHETIC_FIXTURE',
        execution_capture_at=cap,analysis_at=cap,synthetic=True,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')

def fixed_month_encoding():
    f=pa_fixture.TestKernel().fixture()
    # Same fixed observation as the prior W1 test, no further price modification.
    f.iloc[-1]=[100.,100.3,97.,100.1,True]
    rows=[]; labels=[]
    for v,m in zip(f.itertuples(),pd.date_range('2000-01-01',periods=len(f),freq='MS',tz='UTC')):
        days=pd.date_range(m,m+pd.offsets.MonthEnd(),tz='UTC')
        labels.extend(days); rows.append((v.open,v.high,v.low,v.close,True))
        rows.extend([(v.close,v.close,v.close,v.close,True)]*(len(days)-1))
    return pd.DataFrame(rows,index=pd.DatetimeIndex(labels),columns=f.columns)

class IndependentMN(unittest.TestCase):
    def test_exact_calendar_and_gaps(self):
        f=higher_fixture.TestHigher().fixture()
        d,k=inputs(f); s,r=evaluate(d,**k)
        print('MN_FIXED_NATIVE_CALENDAR',s['full_contiguous_groups'],s['status'],s.get('standard_shapes'),len(r))
        self.assertEqual(s['full_contiguous_groups'],25)
        self.assertEqual(s['last_complete_group'],'2025-01-31')
        self.assertFalse(s['formal_history_count_only'])
        self.assertEqual(s['formal_prior_required'],60)
        d,k=inputs(f.drop(pd.Timestamp('2025-01-31',tz='UTC')))
        self.assertEqual(evaluate(d,**k)[0]['status'],'INSUFFICIENT_CONTIGUOUS_MN_GROUPS')
        d,k=inputs(f.drop(pd.Timestamp('2025-02-02',tz='UTC')))
        self.assertEqual(evaluate(d,**k)[0]['status'],'ELAPSED_D1_CONTINUITY_UNPROVED')
        d,k=inputs(f);k['synthetic']=False
        self.assertEqual(evaluate(d,**k)[0]['status'],'NOT_RUN_REAL_MN_EXECUTION_ADMISSION_UNPROVED')

    def test_fixed_exact_month_encoding(self):
        d,k=inputs(fixed_month_encoding());s,r=evaluate(d,**k)
        scores=[assess_detail(x)['score_lower'] for x in r]
        print('MN_FIXED_MONTH_ENCODING',s['full_contiguous_groups'],s['status'],s.get('standard_shapes'),len(r),s.get('counts'),scores)
        self.assertEqual(s['full_contiguous_groups'],250)
        self.assertEqual(s['standard_shapes'],1)
        self.assertTrue(s['formal_history_count_only'])
        self.assertEqual(s['candidate_count'],len(r))
        self.assertEqual(len(r),3)
        self.assertEqual(scores,[67.0]*3)
        self.assertFalse(any(assess_detail(x)['display_eligible'] for x in r))
        print('MN_LOCAL_LAYOUTS',s['known_current_horizontal_roles'],s['known_local_status_counts'],
              sum(len(x['conditional_plan']['reference_entry_paths']) for x in r),
              sum(len(x['conditional_plan'].get('conditional_local_target_scenarios',[])) for x in r))
        self.assertEqual(s['known_current_horizontal_roles'],5)
        self.assertEqual(s['known_current_path_roles'],5)
        self.assertEqual(s['conditional_reference_path_counts'],{'CONDITIONAL_KNOWN_ROLE_SUBSET_IF_RETAINED':12})
        from src.production.costs import gross_rr
        for item in r:
            pairs=item['monthly_known_role_path_reference']['exclusive_pa_ranges']
            path_rows=item['monthly_known_role_path_reference']['paths']
            self.assertEqual(len(pairs),3)
            self.assertTrue(all(v['known_subset_branch_count']==2 and v['known_subset_gross_RR_range'] is not None for v in pairs))
            for path in path_rows:
                self.assertEqual(path['gross_scenario_RR'],gross_rr(path['reference_entry'],path['reference_stop'],
                    path['known_subset_buffered_target'],item['direction']))
        print('MN_PER_PATH_KNOWN_ROLE',s['known_current_path_roles'],s['conditional_reference_path_counts'],
              'E8_RANGES',sum(len(x['monthly_known_role_path_reference']['exclusive_pa_ranges'])for x in r))

        self.assertEqual(s['known_local_status_counts'],{'NEAREST_KNOWN_LOCAL_VALID_RAW_OBSTACLE_ONLY':3})
        self.assertTrue(all(x['conditional_plan']['effective_target'] is None and x['conditional_plan']['net_RR'] is None
                            for x in r))
        scenarios=[v for x in r for v in x['conditional_plan'].get('conditional_local_target_scenarios',[])]
        self.assertTrue(all(v.get('actual_fill') is None for v in scenarios))
        for x in r:
            self.assertEqual((x['execution_period'],x['origin_period']),('MN','MN'))
            self.assertEqual(x['monthly_independent_receipt']['prior_complete_months'],249)
            self.assertIsNone(x['formal_trade_eligible']); self.assertIsNone(x['reference_RR'])
            self.assertIsNone(x['actual_stop']); self.assertFalse(x['actual_order'])
            self.assertEqual(x['display_threshold'],70)
            self.assertEqual({p['path'] for p in x['conditional_plan']['reference_entry_paths']},{'E2','E5','E6','E7'})

    def test_exact_role_path_overlap_and_tie(self):
        from copy import deepcopy
        from src.research_simplified.hybrid_known_seven_path_reference import calculate
        # Use the fixed fixture, then isolate arithmetic of synthetic
        # hypothetical known-role subsets (not new candidate evidence).
        d,k=inputs(fixed_month_encoding());_,r=evaluate(d,**k)
        x=r[0];inv=deepcopy(x['monthly_independent_receipt']['known_path_inventory'])
        entry=x['conditional_plan']['reference_entry_paths'][0]['reference_price']
        desired='resistance' if x['direction']=='long' else 'support'
        row=next(v for v in inv['known_geometry'] if v['role']==desired)
        row['bounds']=[entry-0.01,entry+0.01]
        raw=next(v for v in inv['raw_geometry_in_memory'] if v['identity']==row['identity'])
        raw['bounds']=row['bounds']
        result=calculate(x,inv)['paths'][0]
        self.assertEqual(result['status'],'KNOWN_ROLE_OVERLAP_OR_TIE_NO_SCENARIO')
        self.assertIsNone(result['gross_scenario_RR'])
        inv=deepcopy(x['monthly_independent_receipt']['known_path_inventory'])
        row=next(v for v in inv['known_geometry'] if v['role']==desired)
        original=calculate(x,inv)['paths'][0]['nearest_role_proof_id']
        row=next(v for v in inv['known_geometry'] if v['proof_id']==original)
        other=deepcopy(row);other['identity']=('SYNTHETIC_TIED_ROLE',);other['proof_id']='b'*64
        inv['known_geometry'].append(other)
        raw=deepcopy(next(v for v in inv['raw_geometry_in_memory'] if v['identity']==row['identity']))
        raw['identity']=other['identity'];inv['raw_geometry_in_memory'].append(raw)
        result=calculate(x,inv)['paths'][0]
        self.assertEqual(result['status'],'KNOWN_ROLE_OVERLAP_OR_TIE_NO_SCENARIO')
        self.assertIsNone(result['gross_scenario_RR'])

    def test_elapsed_month_adverse_excludes_long(self):
        f=fixed_month_encoding()
        # Negative control, never used for positive search.
        f.loc[f.index[-1]+pd.Timedelta(days=1)]=[90.,90.,90.,90.,True]
        d,k=inputs(f);s,r=evaluate(d,**k)
        self.assertEqual(s['elapsed_daily_closes'],1)
        self.assertGreater(s['counts']['ROLE_ADVERSE_CLOSE'],0)
        self.assertFalse(any(x['direction']=='long' for x in r))

    def test_same_owner_report_and_receipt_scope(self):
        from src.research_simplified import hybrid_owner_scan as scan,hybrid_phase_paired_report as report
        from src.research_simplified.hybrid_stage_score_v12 import DEFINITION_SHA256
        from src.research_simplified.hybrid_private_report import _scope_from_owner
        from src.collectors import hybrid_twelve_owner as owner
        from copy import deepcopy
        d,_=inputs(fixed_month_encoding());d['asset']='G18'
        with patch.object(scan,'_read',return_value=(d['frame'].iloc[-250:],d['captured_at'],.01,1,None,d)) as read:
            result=scan.run_synthetic_monthly_owner(Path('/unused'),'G18')
        read.assert_called_once()
        ds=result['candidate_details']['candidates']
        self.assertEqual(len(ds),3)
        if ds:
            bad=deepcopy(result);x=bad['candidate_details']['candidates'][0]
            x['monthly_independent_receipt']['derived_monthly_sha256']='0'*64
            bad['candidate_details']['candidate_details_sha256']=owner._digest(bad['candidate_details']['candidates'])
            with self.assertRaisesRegex(ValueError,'REPORT_MONTHLY_PA_EVIDENCE'):_scope_from_owner(bad,synthetic=True)
            # Re-sign a fabricated path reference; exact recalculation from
            # the same independently proved role inventory still rejects it.
            from src.research_simplified.hybrid_math import digest
            bad=deepcopy(result);x=bad['candidate_details']['candidates'][0]
            q=x['monthly_known_role_path_reference']
            q['paths'][0]['gross_scenario_RR']+=1
            q['reference_sha256']=digest({k:v for k,v in q.items()if k!='reference_sha256'})
            bad['candidate_details']['candidate_details_sha256']=owner._digest(bad['candidate_details']['candidates'])
            with self.assertRaisesRegex(ValueError,'REPORT_MONTHLY_PATH_REFERENCE'):_scope_from_owner(bad,synthetic=True)

        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'out'
            report.write_same_process([result],p,synthetic=True,model_definition_sha=DEFINITION_SHA256)
            self.assertEqual((p/'paired-report.zh.html').read_text().count('MN PA E1信号收盘锚定局部条件目标'),len(ds))
            r=json.loads((p/'paired-report.json').read_text())
            self.assertEqual(len(r['pair_rows']),len(ds))
            self.assertTrue(all(x['period']=='MN' and x['strategy']=='PA' for x in r['pair_rows']))
            self.assertEqual(r['pool_coverage']['global']['computed_strategy_cells'],1)
            self.assertEqual(r['pool_coverage']['etf']['coverage'],'NOT_RUN')
            print('MN_OWNER_REPORT',len(r['pair_rows']),len(r['boards']['new']['global']),r['pool_coverage']['etf']['coverage'])
