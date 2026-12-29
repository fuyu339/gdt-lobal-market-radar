"""Exercise existing typed PA adapter and formal decision consumer integrity."""
import unittest
from copy import deepcopy
from hashlib import sha256
import json
from tests import test_pa_typed_execution_clock as prior_clock
from src.production.integration.formal_rr_join import verify_join_for_plan
from src.production.decisions import assess_plan

def seal(row):
    return sha256(json.dumps(row,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()

class PAFormalClockConsumerBinding(unittest.TestCase):
    def plan(self,buy=100.45):
        f=prior_clock.PATypedExecutionClock()
        out=f.run_typed(f.fixture(buy))
        return next(p for p in out['observed_plans'] if p['path_id']=='E1'),f.fixture(buy)[1]

    def test_valid_and_tampered_clock_receipt(self):
        for buy, classification in ((100.45,'QUALIFIED'),(103.45,'PROVED_NEGATIVE')):
            p,asset=self.plan(buy)
            good=verify_join_for_plan(p,allow_synthetic=True)
            self.assertTrue(good['receipt_verified'])
            self.assertEqual(good['synthetic_classification'],classification)
            bad=[]
            removed=deepcopy(p);removed.pop('pa_execution_clock_evidence');bad.append(removed)
            changed=deepcopy(p);changed['pa_execution_clock_evidence']['clock_times']['cost_valid_through']='2020-01-01T00:00:00+00:00';bad.append(changed)
            swapped=deepcopy(p);swapped['pa_execution_clock_evidence']['path_id']='E2';bad.append(swapped)
            # Even resealing the clock separately cannot replace the original
            # source binding in the execution receipt.
            resealed=deepcopy(p);r=resealed['pa_execution_clock_evidence'];r['clock_times']['current_at']='2020-01-01T00:00:00+00:00'
            r['receipt_sha256']=seal({k:v for k,v in r.items() if k!='receipt_sha256'});bad.append(resealed)
            for i,forged in enumerate(bad):
                with self.subTest(buy=buy,variant=i):
                    v=verify_join_for_plan(forged,allow_synthetic=True)
                    self.assertFalse(v['receipt_verified'])
                    self.assertIsNone(v['gate'])
                    self.assertEqual(v['classification'],'UNKNOWN')
                    self.assertIsNot(assess_plan(asset,forged,allow_synthetic=True)['eligible'],True)

    def test_resigned_clock_shape_and_operands_not_authority(self):
        p,_=self.plan()
        for field,value in [('path_id','E2'),('typed_cost_sha256','a'*64),('quote_side','bid'),
                            ('clock_times',None),('actual_clock_verified',True)]:
            q=deepcopy(p);r=q['pa_execution_clock_evidence'];r[field]=value
            r['receipt_sha256']=seal({k:v for k,v in r.items()if k!='receipt_sha256'})
            q['adapter_source_binding']['pa_execution_clock_sha256']=r['receipt_sha256']
            q['execution_binding']['source']=q['adapter_source_binding']
            j=q['formal_path_rr_evidence'];j['execution_binding_sha256']=seal(q['execution_binding'])
            j['receipt_sha256']=seal({k:v for k,v in j.items()if k!='receipt_sha256'})
            with self.subTest(field=field):
                v=verify_join_for_plan(q,allow_synthetic=True)
                self.assertFalse(v['receipt_verified']);self.assertIsNone(v['gate'])
        self.assertIsNone(verify_join_for_plan(p)['gate'])
