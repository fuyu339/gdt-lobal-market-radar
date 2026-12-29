"""Real frozen G adapter, synthetic only: downstream clock transport integrity."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import unittest
from tests import test_production_g_adapter as fixtures
from tests import test_formal_path_rr_consumer as consumer
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import verify_join_for_plan,classify_bound_plan
from src.production.decisions import assess_plan

def seal(v):
    return sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()

class GFormalClockTransport(unittest.TestCase):
    def make_plan(self,negative=False):
        req=fixtures.make()
        if negative:
            lower=replace(req.obstacles.obstacles[0],lower=106.,upper=106.4)
            req=replace(req,obstacles=replace(req.obstacles,obstacles=(lower,)))
        r=run_g_adapter(req)
        self.assertEqual(r.status,'COMPLETE')
        return req,decision_plan_from_g_event(r.events['G1'],evidence=r.evidence)

    def test_transport_reference_clock_cannot_disagree_with_verified_risk(self):
        for negative in (False,True):
            req,p=self.make_plan(negative)
            expected='PROVED_NEGATIVE' if negative else 'QUALIFIED'
            self.assertEqual(verify_join_for_plan(p,allow_synthetic=True)['synthetic_classification'],expected)
            for key in ('quote_reference_at','quote_current_at','cutoff','signal_as_of','zone_as_of'):
                with self.subTest(negative=negative,key=key):
                    q=deepcopy(p);q['production_g_evidence'][key]='2020-01-01T00:00:00+00:00'
                    result=verify_join_for_plan(q,allow_synthetic=True)
                    self.assertIsNone(result['gate'])
                    self.assertFalse(result['receipt_verified'])
                    second=classify_bound_plan(q,synthetic=True,obstacle_complete=True,protection_verified=True,entry_reference_verified=True,cost_review_status='SYNTHETIC_VERIFIED')
                    self.assertEqual(second['synthetic_classification'],'UNKNOWN')
                    self.assertIsNot(assess_plan(consumer.asset(req),q,allow_synthetic=True)['eligible'],True)

    def test_clock_receipt_missing_wrong_scope_cost_or_time_even_if_resealed(self):
        req,p=self.make_plan()
        receipt=p['g_execution_clock_evidence']
        self.assertEqual(receipt['lane'],'SYNTHETIC_ONLY')
        self.assertIsNone(receipt['actual_fill'])
        absent=deepcopy(p);del absent['g_execution_clock_evidence']
        self.assertIsNone(verify_join_for_plan(absent,allow_synthetic=True)['gate'])
        for fn in (
            lambda r:r.update(path_id='G2'),
            lambda r:r.update(typed_cost_sha256='a'*64),
            lambda r:r.update(quote_proof_id='other'),
            lambda r:r['clock_times'].update(cost_valid_through='2020-01-01T00:00:00+00:00'),
            lambda r:r['clock_times'].update(confirmation_known_at='2020-02-17T00:00:00+00:00'),
            lambda r:r.update(actual_clock_verified=True),
        ):
            q=deepcopy(p);r=q['g_execution_clock_evidence'];fn(r)
            r['receipt_sha256']=seal({k:v for k,v in r.items() if k!='receipt_sha256'})
            q['production_g_evidence']['g_execution_clock_evidence']=r
            q['adapter_source_binding']['g_execution_clock_sha256']=r['receipt_sha256']
            q['execution_binding']['source']=q['adapter_source_binding']
            j=q['formal_path_rr_evidence'];j['execution_binding_sha256']=seal(q['execution_binding'])
            j['receipt_sha256']=seal({k:v for k,v in j.items() if k!='receipt_sha256'})
            self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])
        self.assertIsNone(verify_join_for_plan(p)['gate'])
