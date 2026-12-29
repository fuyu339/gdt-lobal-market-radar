"""Complete quote coverage cannot have been verified before its cutoff."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from unittest import TestCase
import pandas as pd
from tests import test_pa_typed_execution_clock as prior_pa
from tests.test_g_verified_live_quote_path_1415 import case
from tests.test_g_typed_archive_lifecycle_binding import typed
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import verify_join_for_plan
from src.production.decisions import assess_plan


def seal(v):
    return sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()


class FormalQuoteCoverageClock(TestCase):
    def pa(self,verified='cutoff'):
        x=prior_pa.PATypedExecutionClock();f,a,h,c,i,cut,arch,cost=x.fixture(100.45)
        cur=cut-pd.Timedelta(minutes=1)
        quotes=arch.quotes.copy();quotes.index=pd.DatetimeIndex([quotes.index[0],cur])
        c=replace(c,quote=replace(c.quote,observed_at=cur))
        stamp={'cutoff':cut,'early':cur,'future':cut+pd.Timedelta(seconds=1)}[verified]
        return x.run_typed((f,a,h,c,i,cut,replace(arch,quotes=quotes,verified_at=stamp),cost)),a

    def g(self,path='G1',verified='cutoff'):
        req,_=case(path);price=req.quote.quote.reference_price
        pair=(price,price+.02) if req.quote.side=='bid' else (price-.02,price)
        req,_=typed(req,[pair,pair]);q=req.quote
        stamp={'cutoff':req.cutoff,'early':q.current_at,'future':req.cutoff+pd.Timedelta(seconds=1)}[verified]
        q=replace(q,quote_archive=replace(q.quote_archive,verified_at=stamp),verified_at=stamp)
        a={'instrument_id':'G11','symbol':'XAU/USD','snapshot_id':'snapshot','asset_class':'GOLD','quality_grade':'S','checks_passed':5}
        return run_g_adapter(replace(req,quote=q)),a

    def test_pa_older_endpoint_is_valid_only_with_coverage_proved_at_cutoff(self):
        good,a=self.pa();p=next(x for x in good['observed_plans']if x['path_id']=='E1')
        self.assertTrue(assess_plan(a,p,allow_synthetic=True)['eligible'])
        self.assertAlmostEqual(p['formal_path_rr_evidence']['synthetic_net_RR'],2.280254777070064)
        for mode in ('early','future'):
            with self.subTest(mode=mode):
                bad,_=self.pa(mode);receipt=bad['formal_path_rr_evidence']['E1']
                self.assertEqual(receipt['synthetic_classification'],'UNKNOWN')
                self.assertIsNone(receipt['synthetic_net_RR'])
                self.assertIsNone(receipt['formal_rr_pass'])
                q=next(x for x in bad['observed_plans']if x['path_id']=='E1')
                self.assertIsNot(assess_plan(a,q,allow_synthetic=True)['eligible'],True)

    def test_mirrored_g_older_endpoint_is_valid_only_with_coverage_proved_at_cutoff(self):
        for path in ('G1','G4'):
            good,a=self.g(path);p=decision_plan_from_g_event(good.events[path],evidence=good.evidence)
            self.assertTrue(assess_plan(a,p,allow_synthetic=True)['eligible'])
            self.assertEqual(good.evidence['formal_path_rr_evidence']['synthetic_classification'],'QUALIFIED')
            for mode in ('early','future'):
                with self.subTest(path=path,mode=mode):
                    bad,_=self.g(path,mode);receipt=bad.evidence['formal_path_rr_evidence']
                    self.assertEqual(bad.status,'BLOCKED')
                    self.assertIsNone(bad.eligible)
                    self.assertEqual(receipt['synthetic_classification'],'UNKNOWN')
                    self.assertIsNone(receipt['synthetic_net_RR'])

    def test_self_resealed_coverage_clock_cannot_restore_typed_rr_gate(self):
        pa,_=self.pa();g,_=self.g();plans=[next(p for p in pa['observed_plans']if p['path_id']=='E1'),
                                      decision_plan_from_g_event(g.events['G1'],evidence=g.evidence)]
        for original in plans:
            with self.subTest(method=original['method']):
                self.assertTrue(verify_join_for_plan(original,allow_synthetic=True)['gate'])
                p=deepcopy(original);method=p['method'].lower();key=method+'_execution_clock_evidence';r=p[key]
                # The final quote really exists. Only the purported proof of
                # completeness is falsely dated before the known-through end.
                r['clock_times']['quote_verified_at']=r['clock_times']['current_at']
                r['receipt_sha256']=seal({k:v for k,v in r.items()if k!='receipt_sha256'})
                if method=='g':p['production_g_evidence'][key]=r
                p['adapter_source_binding'][method+'_execution_clock_sha256']=r['receipt_sha256']
                p['execution_binding']['source']=p['adapter_source_binding']
                j=p['formal_path_rr_evidence'];j['execution_binding_sha256']=seal(p['execution_binding'])
                j['receipt_sha256']=seal({k:v for k,v in j.items()if k!='receipt_sha256'})
                v=verify_join_for_plan(p,allow_synthetic=True)
                self.assertIsNone(v['gate']);self.assertFalse(v['receipt_verified'])
