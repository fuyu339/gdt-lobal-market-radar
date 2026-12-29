"""Independent score inputs may not be substituted below an unchanged typed source clock."""
from copy import deepcopy
from dataclasses import replace
import unittest
from hashlib import sha256
import json
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_g_typed_archive_lifecycle_binding import typed
from tests.test_pa_typed_execution_clock import PATypedExecutionClock
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import classify_bound_plan,verify_join_for_plan
from src.production.decisions.score import score_receipt,score_input_sha256
from src.production.decisions import assess_plan

def fixture(method,orientation='down'):
    dirs=dict.fromkeys(('MN','W1','D1'),orientation)
    if method=='G':
        q,_=case('G1');r=q.quote.quote.reference_price
        req,_=typed(replace(q,environment=dirs),[(r-.02,r),(r-.02,r)])
        out=run_g_adapter(req)
        p=decision_plan_from_g_event(out.events['G1'],evidence=out.evidence)
        p['formal_path_rr_evidence']=out.evidence['formal_path_rr_evidence']
        a={'instrument_id':'G11','symbol':'XAU/USD','snapshot_id':'snapshot','asset_class':'GOLD','quality_grade':'S','checks_passed':5}
        return a,p,'g_execution_clock_evidence',62,82
    x=PATypedExecutionClock();f,a,h,c,i,cut,arc,cost=x.fixture(100.45)
    out=x.run_typed((f,a,replace(h,signal_market_directions=dirs),replace(c,market_directions=dirs),i,cut,arc,cost))
    p=next(p for p in out['observed_plans'] if p['path_id']=='E1')
    return a,p,'pa_execution_clock_evidence',64,84

def substituted(p):
    q=deepcopy(p);inp=dict(q['score_receipt']['inputs']);method=inp.pop('method')
    inp['periods']=dict.fromkeys(('MN','W1','D1'),'up')
    r=score_receipt(method,**inp);pts=r['points']
    q['score_receipt']=r;q['score']=r['score']
    details={'score':r['score'],'environment':pts['environment'],'zone_quality':pts['zone_quality']}
    if method=='PA':
        details.update(environment_detail=r['environment_detail'],pa_quality=pts['signal_quality'],net_rr_score=pts['net_rr'],execution_score=pts['execution'])
    else:
        details.update(g_quality=pts['signal_quality'],net_rr=pts['net_rr'],execution=pts['execution'])
    q['score_details']=details
    q['adapter_source_binding']['score_inputs_sha256']=score_input_sha256(r)
    q['execution_binding']['source']=q['adapter_source_binding']
    q['formal_path_rr_evidence']=classify_bound_plan(q,synthetic=True,obstacle_complete=True,protection_verified=True,
        entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
    return q

class TypedClockScoreSourceBinding(unittest.TestCase):
    def test_source_unchanged_cannot_promote_formal_score(self):
        for method in ('PA','G'):
            with self.subTest(method=method):
                a,p,key,before,after=fixture(method)
                self.assertEqual(p['score'],before)
                self.assertEqual(p[key]['score_inputs_sha256'],score_input_sha256(p['score_receipt']))
                self.assertEqual(verify_join_for_plan(p,allow_synthetic=True)['synthetic_classification'],'QUALIFIED')
                self.assertIs(assess_plan(a,p,allow_synthetic=True)['eligible'],False)
                q=substituted(p)
                self.assertEqual(q['score'],after)
                self.assertEqual(q[key],p[key])
                decision=assess_plan(a,q,allow_synthetic=True)
                print('SYNTHETIC_TYPED_SOURCE_SCORE_BINDING',method,before,after,decision['eligible'],flush=True)
                self.assertIsNot(decision['eligible'],True)
                self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])
    def test_genuine_source_up_and_legacy_receipt_rejection(self):
        for method in ('PA','G'):
            with self.subTest(method=method):
                a,p,key,_,_=fixture(method,'up')
                positive=89 if method=='PA' else 82
                self.assertEqual(p['score'],positive)
                self.assertIs(assess_plan(a,p,allow_synthetic=True)['eligible'],True)
                self.assertEqual(verify_join_for_plan(p,allow_synthetic=True)['synthetic_classification'],'QUALIFIED')
                q=deepcopy(p)
                clock=q[key];clock.pop('score_inputs_sha256')
                clock['schema']=clock['schema'].replace('_V6','_V5')
                clock.pop('receipt_sha256')
                clock['receipt_sha256']=sha256(json.dumps(clock,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()
                q['adapter_source_binding'][key.replace('_evidence','_sha256')]=clock['receipt_sha256']
                if method=='G':q['production_g_evidence'][key]=clock
                q['execution_binding']['source']=q['adapter_source_binding']
                q['formal_path_rr_evidence']=classify_bound_plan(q,synthetic=True,obstacle_complete=True,protection_verified=True,
                    entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
                self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])
                self.assertIsNot(assess_plan(a,q,allow_synthetic=True)['eligible'],True)
                print('SYNTHETIC_FRESH_SCORE_POSITIVE_LEGACY_REJECTED',method,positive,flush=True)

if __name__=='__main__':unittest.main()
