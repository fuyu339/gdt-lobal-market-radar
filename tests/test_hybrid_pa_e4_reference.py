import unittest
from collections import Counter
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache, Scope
from src.research_simplified.hybrid_conditional_plan import build,known_local_obstacle
from src.research_simplified.hybrid_math import digest
from tests.test_hybrid_current_kernel import TestKernel
from tests.test_hybrid_conditional_plan import fixture

class PaE4Reference(unittest.TestCase):
    def test_fixed_h4_existing_current_scan(self):
        f=TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1];iid='SYNTHETIC_H4_PA_UNIT';cap='2024-03-01T00:00:00+00:00';src='SYNTHETIC_FIXTURE'
        cache=PrefixCache(f,Scope(iid,src,'H4',cap,h))
        a,rows=_calculate_bound(f,iid,iid,src,cap,h,synthetic=True,period='H4',return_private_details=True,
                prefix_cache=cache,tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        self.assertEqual(len(rows),24);self.assertEqual(a['strategy_results']['PA']['at_least70'],0)
        self.assertEqual(sum(len(d['conditional_plan']['reference_entry_paths']) for d in rows),96)
        chosen=[d for d in rows if 'conditional_pa_e4_reference'in d['conditional_plan']]
        self.assertEqual(len(chosen),2)
        from src.research_simplified import hybrid_phase_paired_report as report, hybrid_stage_score_v12 as scoring
        from tests.test_hybrid_phase_paired_report import scope, NOW
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from hashlib import sha256
        asset={'instrument_id':iid,'symbol':iid,'pool':'global','name':'固定合成H4'}
        view=report._build([scope(asset,rows,period='H4')],synthetic=True,fixture_roster=[asset],now=NOW,model_definition_sha=scoring.DEFINITION_SHA256)
        with TemporaryDirectory() as t:
            out=Path(t).resolve()/'report';rec=report._write(view,out)['file_receipt']
            html=(out/'paired-report.zh.html').read_bytes()
            self.assertEqual(sha256(html).hexdigest(),rec['file_sha256']['paired-report.zh.html'])
            self.assertEqual(html.decode().count('PA E4独立区边止损条件参考'),2)
            self.assertEqual(len(view['boards']['new']['global']),0)
            import json
            pin=json.loads((out.with_name(out.name+'.receipt-pin.json')).read_text())
            self.assertEqual(pin['receipt_sha256'],sha256((out/'receipt.json').read_bytes()).hexdigest())
            from copy import deepcopy
            bad=deepcopy(view);bad['lane']='PRIVATE_CURRENT_PRODUCT'
            self.assertNotIn('PA E4独立区边止损条件参考',report._render(bad).decode())
            bad=deepcopy(view)
            for r in bad['pair_rows']:
                r['detail']['lane']='PRIVATE_CURRENT_PRODUCT'
            self.assertNotIn('PA E4独立区边止损条件参考',report._render(bad).decode())
            bad=deepcopy(view)
            for r in bad['pair_rows']:
                ref=r['detail']['conditional_plan'].get('conditional_pa_e4_reference')
                if ref is not None:ref['gross_scenario_RR']=999.
            self.assertNotIn('PA E4独立区边止损条件参考',report._render(bad).decode())
            print('PA_E4_PRIVATE_REPORT',len(rec['file_sha256']),2,len(view['boards']['new']['global']))
        print('PA_E4_FIXED_H4',len(rows),len(chosen),Counter(d['position_type']for d in chosen),
              [(d['conditional_plan']['conditional_pa_e4_reference']['same_geometry_as_E2'],
                d['conditional_plan']['conditional_pa_e4_reference']['risk_distance'],
                d['conditional_plan']['conditional_pa_e4_reference']['gross_scenario_RR'])for d in chosen])
        for d in chosen:
            q=d['conditional_plan']['conditional_pa_e4_reference'];self.assertEqual(d['position_type'],'horizontal')
            self.assertLessEqual(q['reference_stop'],97.)
            self.assertIsNone(q['global_first_obstacle']);self.assertFalse(q['score_authority']);self.assertIsNone(q['net_RR'])
            self.assertEqual(build(d),d['conditional_plan'])
    def test_fixed_independent_stop_mirror_and_unknown(self):
        # Exact synthetic arithmetic control; not market data or a detector success.
        for direction in ('long','short'):
            d=fixture();sign=1 if direction=='long'else -1
            lo,hi=([99.1,101.] if sign==1 else [99.,100.9]);extreme=99. if sign==1 else 101.
            model_stop=extreme-sign*.2;role='support'if sign==1 else'resistance'
            d.update(lane='SYNTHETIC_ONLY',direction=direction,origin_period='D1',execution_period='D1',position_type='horizontal',
                     current_role_verified=True,original_role=role,instrument_id='SYNTHETIC_E4',
                     layout_geometry_bounds=[lo,hi],conditional_model_protection=model_stop,
                     reference_current_close=103. if sign==1 else 97.)
            atoms=d['stage_proof_ownership']['atoms']
            def update(name,e):
                t=atoms[name][0];t['observation_material']['evidence']=e;t['observation']=digest(t['observation_material'])
            update('position_geometry',{'exact_origin_geometry':['D1','z','v',role,['prior'],lo.hex(),hi.hex()]})
            update('position_original_role',{'role':role})
            bar=(100.,104.,99.,103.) if sign==1 else (100.,101.,96.,97.)
            update('pa_standard_shape',{'bars':[[d['B_nominal_observation'],*[v.hex()for v in bar]]]})
            ref={'nominal_protection_valid':True,'conditional_model_protection':model_stop,'tick_basis':'EXPLICIT_CONDITIONAL_TICK',
                 'conditional_target_buffer_basis':{'tick_size':.01,'atr_prior':2.,'target_buffer':.1}}
            update('protection_valid',ref);d['conditional_reference']=dict(ref)
            own=d['stage_proof_ownership'];own['ownership_sha256']=digest({k:v for k,v in own.items() if k!='ownership_sha256'})
            edge=110. if sign==1 else 90.
            d['nearest_known_local_obstacle']=known_local_obstacle(rows=[dict(identity='opp',geometry=True,anchor=True,role_verified=True,
                 method='horizontal',stars=3,lower=edge,upper=edge,role='resistance'if sign==1 else'support')],direction=direction,entry=d['reference_current_close'],atr=2.)
            p=build(d);q=p['conditional_pa_e4_reference']
            self.assertFalse(q['same_geometry_as_E2']);self.assertAlmostEqual(q['risk_distance'],5.11)
            self.assertAlmostEqual(q['gross_scenario_RR'],5.89/5.11)
            self.assertEqual(len(p['reference_entry_paths']),4)
            self.assertIsNone(q['global_first_obstacle']);self.assertIsNone(q['net_RR']);self.assertFalse(q['score_authority'])
            print('PA_E4_MIRROR_CONTROL',direction,q['risk_distance'],q['gross_scenario_RR'])
            # Mismatched geometry and unproved dynamic bounds cannot acquire E4.
            self.assertNotIn('conditional_pa_e4_reference',build({**d,'layout_geometry_bounds':[lo+.01,hi]}))
            self.assertNotIn('conditional_pa_e4_reference',build({**d,'position_type':'trendline'}))
            self.assertNotIn('conditional_pa_e4_reference',build({**d,'lane':'PRIVATE_CURRENT_PRODUCT'}))
