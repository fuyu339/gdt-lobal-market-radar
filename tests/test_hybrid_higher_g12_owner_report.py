"""Fixed raw synthetic frame -> shared owner logic -> paired Chinese ranking.

Reader is mocked at the admitted-owner boundary; actual strategy, higher
roles, scoring and report code run without mocking. Not a live/store test.
"""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.research_simplified import hybrid_owner_scan as scan,hybrid_phase_paired_report as report
from src.research_simplified.hybrid_stage_score_v12 import DEFINITION_SHA256
from tests.test_hybrid_higher_g12 import HigherG12

class HigherOwnerReport(unittest.TestCase):
    def test_fixed_higher_a_runs_in_same_capture_and_reaches_report(self):
        d,k=HigherG12().inputs();d['asset']='G18'
        f=k['execution_frame'];cap=k['execution_capture_at']
        with patch.object(scan,'_read',return_value=(f,cap,.01,1,None,d))as reader:
            r=scan._run(Path('/unused-synthetic-reader'),'G18','D1',synthetic=True,return_private_details=True,
                include_multiperiod_context=True)
        reader.assert_called_once()
        self.assertEqual(r['higher_g12_context']['separately_scored_candidate_count'],46)
        self.assertEqual(r['branch_errors'],{})
        hd=[x for x in r['candidate_details']['candidates']if 'higher_g12_role_receipt'in x]
        self.assertEqual(len(hd),75)
        self.assertEqual(r['higher_dynamic_g12_context']['separately_scored_candidate_count'],29)
        dynamic=[x for x in hd if x['position_type'] in ('trendline','channel')]
        self.assertEqual(len(dynamic),29)
        from src.research_simplified.hybrid_higher_dynamic_g12 import verify_raw_member_T
        from copy import deepcopy
        from src.research_simplified.hybrid_math import digest
        members=[verify_raw_member_T(x['higher_g12_role_receipt']) for x in dynamic]
        self.assertTrue(all(m is not None for m in members))
        self.assertTrue(all(m['T_atoms']['zone_age'] is None and m['T_atoms']['freshness'] is None
                            and m['fused_T'] is None and m['Attention'] is None and m['score_authority'] is False for m in members))
        self.assertEqual(set(tuple(m['T_interval'])for m in members),{(36.0,76.0),(42.0,82.0)})
        print('W1_G12_RAW_MEMBER_T',len(members),sorted(set(tuple(m['T_interval'])for m in members)))
        # Independent weekly aggregation over source days ending at the exact
        # completed weekly close, and independent scalar pivot/slope/C checks.
        from src.research_simplified.hybrid_higher_dynamic_g12 import verify_completed_weekly_CR
        from src.production.structure.reviewer import oracle,_tr_atr
        import pandas as pd
        import numpy as np
        from collections import Counter
        vals=[]
        for item in dynamic:
            e=item['higher_g12_role_receipt'];a=e['evidence_A']
            qw=e['completed_weekly_CR'];n=a['complete_idx']+1
            end=pd.Timestamp(a['completed_end'])-pd.Timedelta(days=1)
            days=d['frame'].loc[end-pd.Timedelta(days=7*n-1):end]
            self.assertEqual(len(days),7*n)
            w=days.resample('W-SUN').agg({'open':'first','high':'max','low':'min','close':'last','is_closed':'all'})
            _,pts=oracle(w,'W1',include_points=True)
            hi=[v[2] for v in pts if v[1]=='resistance'][-3:];lo=[v[2] for v in pts if v[1]=='support'][-3:]
            ds=[y-x for z in (hi,lo) for x,y in zip(z,z[1:])]
            rs=25*max(sum(x>0 for x in ds),sum(x<0 for x in ds)) if len(hi)==len(lo)==3 else None
            atr=_tr_atr(w)[-1][-1]
            norm=abs(np.polyfit(np.arange(20),w.close.iloc[-20:].to_numpy(),1)[0])*20/atr
            slope=next((v for lim,v in [(2,100),(1.5,85),(1,70),(.5,50),(.25,30)] if norm>=lim),15)
            model=a['model'];point=model['base_price']+model['slope']*(n-1-model['base_idx'])+model['offset']
            distance=abs(point-float(w.close.iloc[-1]))/atr
            c=next((v for lim,v in [(.5,100),(1,85),(2,70),(3,55),(5,35)] if distance<=lim),15)
            q=verify_completed_weekly_CR(e);self.assertIsNotNone(q)
            self.assertEqual(q['atoms'],{'C':c,'R_structure':rs,'R_slope':slope,'R_retracement':None})
            self.assertFalse(q['score_authority']);self.assertIsNone(q['Attention'])
            vals.append(q)
        print('W1_COMPLETED_CR',len(vals),dict(Counter(tuple(x['atoms'].values()) for x in vals)),min(x['conditional_raw_member_S_interval'][0] for x in vals),max(x['conditional_raw_member_S_interval'][1] for x in vals))

        forged=deepcopy(dynamic[0]['higher_g12_role_receipt'])
        q=forged['raw_member_T_partial'];q['T_atoms']['reaction']=0
        q['quality_sha256']=digest({k:v for k,v in q.items()if k!='quality_sha256'})
        forged['receipt_sha256']=digest({k:v for k,v in forged.items()if k!='receipt_sha256'})
        self.assertIsNone(verify_raw_member_T(forged))
        self.assertIsNone(verify_completed_weekly_CR(forged))
        wrong=deepcopy(dynamic[0]['higher_g12_role_receipt'])
        q=wrong['completed_weekly_CR'];q['atoms']['C']=15
        wrong['receipt_sha256']=digest({k:v for k,v in wrong.items() if k!='receipt_sha256'})
        self.assertIsNone(verify_completed_weekly_CR(wrong))
        wrong=deepcopy(dynamic[0]['higher_g12_role_receipt'])
        wrong['completed_weekly_CR']['completed_projection']+=1
        wrong['receipt_sha256']=digest({k:v for k,v in wrong.items() if k!='receipt_sha256'})
        self.assertIsNone(verify_completed_weekly_CR(wrong))
        self.assertTrue(all(x['conditional_plan']['provisional_watch_paths'][0]['future_projection_must_be_rechecked'] for x in dynamic))
        self.assertTrue(all('known_seven_path_reference' in x for x in hd))
        local=[p for x in hd for p in x['known_seven_path_reference']['paths']]
        combined=[p for x in hd for p in (x['higher_obstacle_diagnostic']['known_combined_layout_paths']or{}).get('paths',[])]
        self.assertGreater(len(local),0);self.assertEqual(len(local),len(combined))
        wk=r['higher_obstacle_context']['periods']['W1']
        self.assertTrue(wk['elapsed_daily_role_continuity_proved'])
        self.assertEqual(wk['unproved_continuity_role_count'],0)
        print('CURRENT_W1_OBSTACLE_CONTINUITY',wk['elapsed_daily_closes'],wk['known_valid_raw_horizontal'],wk['adverse_close_role_not_current'])
        self.assertEqual(wk['known_current_dynamic_roles'],29)
        current=[p for p in combined if 'W1'in p['nearest_known_periods'] and any(m in ('trendline','channel')for m in p['nearest_known_methods'])]
        self.assertTrue(current)
        self.assertTrue(all(p['future_projection_must_be_rechecked'] and p['nearest_projected_role_receipts'] for p in current))
        print('CURRENT_DYNAMIC_OBSTACLE_PATHS',len(current),sum(p['gross_scenario_RR'] is not None for p in current),wk['adverse_dynamic_roles'])
        print('W1_AB_REFERENCE_PATHS',len(local),sum(p['gross_scenario_RR']is not None for p in local),len(combined),
            sum(p.get('gross_scenario_RR')is not None for p in combined))
        self.assertTrue(all(x['origin_period']=='W1'and x['reference_RR']is None for x in hd))
        from copy import deepcopy
        from src.research_simplified.hybrid_private_report import _scope_from_owner
        from src.research_simplified.hybrid_math import digest
        from src.collectors.hybrid_twelve_owner import _digest
        inv=r['candidate_details']['known_higher_path_inventory_receipt']
        self.assertNotIn('private_path_inventory_receipt',r['higher_obstacle_context'])
        self.assertEqual(len([v for v in inv['known'] if v['method'] in ('trendline','channel')]),29)
        bad=deepcopy(r);hand=bad['candidate_details']
        selected=next(c for c in hand['candidates'] if any(p.get('nearest_projected_role_receipts') for p in (c.get('higher_obstacle_diagnostic',{}).get('known_combined_layout_paths')or{}).get('paths',[])))
        cross=selected['higher_obstacle_diagnostic']['known_combined_layout_paths']
        path=next(p for p in cross['paths']if p.get('nearest_projected_role_receipts'))
        path['gross_scenario_RR']=999.
        cross['reference_sha256']=digest({k:v for k,v in cross.items()if k!='reference_sha256'})
        hand['candidate_details_sha256']=_digest(hand['candidates'])
        with self.assertRaisesRegex(ValueError,'REPORT_HIGHER_PATH_REPLAY'):
            _scope_from_owner(bad,synthetic=True)
        missing=deepcopy(r);missing['candidate_details'].pop('known_higher_path_inventory_receipt')
        with self.assertRaisesRegex(ValueError,'REPORT_HIGHER_PATH_REPLAY'):
            _scope_from_owner(missing,synthetic=True)
        stale=deepcopy(r);ri=stale['candidate_details']['known_higher_path_inventory_receipt']
        next(v for v in ri['known']if v['method'] in ('trendline','channel'))['projected_at']='2020-01-01T00:00:00Z'
        ri['inventory_sha256']=digest({k:v for k,v in ri.items()if k!='inventory_sha256'})
        with self.assertRaisesRegex(ValueError,'REPORT_HIGHER_PATH_REPLAY'):
            _scope_from_owner(stale,synthetic=True)
        print('CURRENT_HIGHER_PATH_OWNER_REPLAY',len(inv['known']),29,len(current),'forged_RR_rejected','missing_inventory_rejected','stale_projection_rejected')
        with tempfile.TemporaryDirectory()as tmp:
            out=Path(tmp).resolve()/'new'
            rec=report.write_same_process([r],out,synthetic=True,model_definition_sha=DEFINITION_SHA256)
            import json
            data=json.loads((out/'paired-report.json').read_text())
            self.assertEqual(data['lane'],'SYNTHETIC_ONLY')
            hids={x['candidate_id']for x in hd}
            scored=[x for x in data['pair_rows']if x['candidate_id']in hids]
            self.assertEqual(len(scored),75)
            self.assertTrue(all(x['new']is not None for x in scored))
            self.assertTrue(all(not x['new']['display_eligible']for x in scored))
            self.assertTrue(all(x['detail']['formal_trade_eligible'] is None and x['detail']['actual_order'] is False
                and x['detail']['known_seven_path_reference']['global_first_obstacle'] is None
                and x['detail']['higher_obstacle_diagnostic']['known_combined_layout_paths']['effective_target'] is None
                for x in scored))
            self.assertIn('W1_MN_HORIZONTAL_A_TO_D1_APPROACH',str(data['coverage']))
            self.assertIn('W1_NESTED_DYNAMIC_A_TO_D1_APPROACH_SYNTHETIC_ONLY',str(data['coverage']))
            self.assertEqual((out/'paired-report.zh.html').read_text().count('G1/G2已完成W1动态单成员T'),29)
            self.assertEqual((out/'paired-report.zh.html').read_text().count('G1/G2已完成W1原始角色C/R及条件S'),29)
            print('HIGHER_A_OWNER_SYNTHETIC',len(data['pair_rows']),len(scored),
                len(data['boards']['new']['global']),data['pool_coverage']['etf']['coverage'],
                'network=0',rec['safe_summary']['total_paired_count'])
