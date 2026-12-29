import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import pandas as pd
from src.research_simplified.hybrid_current_kernel import _calculate_bound,_frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory
from src.research_simplified.hybrid_known_seven_path_reference import calculate,_e1_signal_close_reference,compact_reference_inventory,verify_owner_reference
from src.research_simplified.hybrid_math import digest
from tests.test_hybrid_current_kernel import TestKernel

class PaE1SignalClose(unittest.TestCase):
    def test_fixed_current_h4_e1_scope_and_report(self):
        f=TestKernel().fixture();f.index=pd.date_range('2024-01-01',periods=250,freq='4h',tz='UTC')
        f.iloc[-1]=[100.,100.3,97.,100.1,True]
        h=_frame_digest(f)[1];iid='SYNTHETIC_H4_PA_UNIT';cap='2024-03-01T00:00:00+00:00';src='SYNTHETIC_FIXTURE'
        cache=PrefixCache(f,Scope(iid,src,'H4',cap,h))
        a,rows=_calculate_bound(f,iid,iid,src,cap,h,synthetic=True,period='H4',return_private_details=True,prefix_cache=cache,
                tick_size=.01,tick_basis='EXPLICIT_CONDITIONAL_TICK')
        _,roles=inventory_handoff(cache,synthetic=True,return_private_details=True)
        inv=compile_inventory(cache,roles,synthetic=True);receipt=compact_reference_inventory(inv)
        for d in rows:
            d['known_seven_path_reference']=calculate(d,inv)
            self.assertTrue(verify_owner_reference(d,receipt,h))
        from copy import deepcopy
        forged=deepcopy(rows[0]);fake=forged['known_seven_path_reference']
        fake['e1_signal_close_reference']['known_subset_buffered_target']=199.
        fake['reference_sha256']=digest({k:v for k,v in fake.items()if k!='reference_sha256'})
        with self.assertRaisesRegex(ValueError,'KNOWN_SEVEN_PATH_REPORT_REPLAY'):
            verify_owner_reference(forged,receipt,h)
        refs=[d['known_seven_path_reference'] for d in rows]
        e1=[r['e1_signal_close_reference']for r in refs if 'e1_signal_close_reference'in r]
        self.assertEqual((len(rows),sum(len(r['paths'])for r in refs),len(e1)),(24,96,24))
        self.assertTrue(all(r['signal_close_anchor']==100.1 and r['actual_first_quote']is None and r['actual_entry']is None
            and r['net_RR']is None and r['gross_scenario_RR']is None and r['global_first_obstacle']is None and r['score_authority']is False for r in e1))
        self.assertEqual(a['strategy_results']['PA']['at_least70'],0)
        print('PA_E1_FIXED_CURRENT_H4',len(rows),96,len(e1),Counter(r['status']for r in e1),
              'signal_close_stop_distance_range',[min(r['signal_close_to_stop_distance']for r in e1),max(r['signal_close_to_stop_distance']for r in e1)],
              'known_subset_targets',sum(r['known_subset_buffered_target']is not None for r in e1))
        # Same computed candidates, explicit synthetic higher edge control.
        from src.research_simplified.hybrid_higher_obstacles import _path_references
        for d in rows:
            sign=1 if d['direction']=='long' else -1
            edge=d['reference_current_close']+sign*.2
            higher=dict(candidate_id=d['candidate_id'],snapshot_id=d['snapshot_id'],source_daily_frame_sha256='a'*64,source_receipts_sha256='b'*64,evaluation_last_daily='2024-01-02')
            higher['known_combined_layout_paths']=_path_references(d,[dict(role='resistance' if sign==1 else 'support',period='W1',method='horizontal',bounds=[edge,edge])],higher,h)
            d['higher_obstacle_diagnostic']=higher
        from src.research_simplified import hybrid_phase_paired_report as report,hybrid_stage_score_v12 as scoring
        from tests.test_hybrid_phase_paired_report import scope,NOW
        asset={'instrument_id':iid,'symbol':iid,'pool':'global','name':'固定合成H4'}
        view=report._build([scope(asset,rows,period='H4')],synthetic=True,fixture_roster=[asset],now=NOW,model_definition_sha=scoring.DEFINITION_SHA256)
        with TemporaryDirectory() as t:
            out=Path(t).resolve()/'report';rec=report._write(view,out)['file_receipt']
            html=(out/'paired-report.zh.html').read_text()
            self.assertEqual(html.count('PA E1信号收盘锚定局部条件目标'),24)
            self.assertEqual(html.count('PA E1信号收盘锚定跨周期条件目标'),24)
            self.assertEqual(len(view['boards']['new']['global']),0)
            print('PA_E1_PRIVATE_REPORT',len(rec['file_sha256']),24,len(view['boards']['new']['global']))
            import json
            from hashlib import sha256
            pin=json.loads((out.with_name(out.name+'.receipt-pin.json')).read_text())
            self.assertEqual(pin['receipt_sha256'],sha256((out/'receipt.json').read_bytes()).hexdigest())
            bad=deepcopy(view);bad['lane']='PRIVATE_CURRENT_PRODUCT'
            self.assertNotIn('PA E1信号收盘锚定局部条件目标',report._render(bad).decode())
            self.assertNotIn('PA E1信号收盘锚定跨周期条件目标',report._render(bad).decode())
            bad=deepcopy(view)
            for r in bad['pair_rows']:
                r['detail']['lane']='PRIVATE_CURRENT_PRODUCT'
            self.assertNotIn('PA E1信号收盘锚定局部条件目标',report._render(bad).decode())
            self.assertNotIn('PA E1信号收盘锚定跨周期条件目标',report._render(bad).decode())
            bad=deepcopy(view)
            for r in bad['pair_rows']:
                v=r['detail']['known_seven_path_reference'];v['e1_signal_close_reference']['actual_first_quote']=100.
                v['reference_sha256']=digest({k:x for k,x in v.items()if k!='reference_sha256'})
            self.assertNotIn('PA E1信号收盘锚定局部条件目标',report._render(bad).decode())
    def test_close_scope_mirror_target_tie_and_quote_unknown(self):
        # Fixed synthetic arithmetic control; no observed quote is invented.
        for direction in ('long','short'):
            sign=1 if direction=='long'else -1;anchor=100.;stop=anchor-sign*2.;edge=anchor+sign*4.
            stamp='2024-01-02T00:00:00+00:00'
            d={'lane':'SYNTHETIC_ONLY','strategy':'PA','direction':direction,'B_nominal_observation':stamp,'current_market_label':stamp,'reference_current_close':anchor}
            atoms={'pa_standard_shape':[{'kind':'PA_STANDARD_PATTERN','observation_material':{'evidence':{'bars':[[stamp,anchor.hex(),anchor.hex(),anchor.hex(),anchor.hex()]]}}}]}
            role={'method':'horizontal','bounds':[edge,edge],'proof_id':'a'*64}
            q={'atr_prior':2.,'target_buffer':.1}
            result=_e1_signal_close_reference(d,atoms,[('only',role)],q,stop)
            self.assertEqual(result['known_subset_buffered_target'],edge-sign*.1)
            self.assertIsNone(result['gross_scenario_RR']);self.assertIsNone(result['actual_first_quote']);self.assertIsNone(result['actual_entry'])
            print('PA_E1_CLOSE_CONTROL',direction,result['signal_close_to_stop_distance'],result['known_subset_buffered_target'])
            tie=_e1_signal_close_reference(d,atoms,[('only',role),('other',role)],q,stop)
            self.assertEqual(tie['status'],'KNOWN_ROLE_OVERLAP_OR_TIE_NO_TARGET');self.assertIsNone(tie['known_subset_buffered_target'])
            self.assertIsNone(_e1_signal_close_reference({**d,'reference_current_close':101.},atoms,[('only',role)],q,stop))
            self.assertIsNone(_e1_signal_close_reference({**d,'lane':'PRIVATE_CURRENT_PRODUCT'},atoms,[('only',role)],q,stop))
