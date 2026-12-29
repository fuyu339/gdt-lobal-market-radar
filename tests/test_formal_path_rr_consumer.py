"""Formal RR join reaching actual consumer gates/report; engineering fixtures only."""
import unittest,hashlib,json,sys
from copy import deepcopy
from dataclasses import replace
import pandas as pd
from src.production.integration.g_adapter import run_g_adapter,decision_plan_from_g_event
from src.production.integration.formal_rr_join import verify_join_for_plan
from src.production.decisions import assess_plan
from src.production.integration.runner import orchestrate_verified_asset,VerifiedAssetContexts,CandidateInventory,GCandidate
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.data.quality import CHECKS
from src.production.reporting import status_statistics
from tests.test_production_g_adapter import make
from tests.test_production_lifecycle_recovery import envelope

def deny(e,a):
    if e in {'socket.connect','socket.getaddrinfo','socket.gethostbyname','urllib.Request'}:raise PermissionError('NETWORK_FORBIDDEN')
sys.addaudithook(deny)

def asset(req):
    return {"instrument_id":"G11","symbol":"XAU/USD","pool":"global","asset_class":"METAL_SPOT",
            "quality_grade":"S","checks_passed":5,"common_data_pass":True,"data_checks":dict.fromkeys(CHECKS,True),
            "snapshot_id":req.frame.snapshot_id,"required_structure":[],"required_execution":["D1"],
            "periods":{"D1":{"approved":True,"source_id":req.frame.source_id}}}

class FormalPathRRConsumer(unittest.TestCase):
    def test_bound_path_result_consumer_and_tamper(self):
        req=make();a=asset(req);good=run_g_adapter(req)
        p=decision_plan_from_g_event(good.events['G1'],evidence=good.evidence)
        self.assertIsNotNone(p['formal_path_rr_evidence'])
        self.assertTrue(assess_plan(a,p,allow_synthetic=True)["eligible"])
        v=verify_join_for_plan(p,allow_synthetic=True)
        self.assertEqual(v["classification"],"UNKNOWN")
        self.assertEqual(v["synthetic_classification"],"QUALIFIED")
        self.assertTrue(v["receipt_verified"]);self.assertIs(v["gate"],True)
        lower=replace(req.obstacles.obstacles[0],lower=106.,upper=106.4)
        bad=run_g_adapter(replace(req,obstacles=replace(req.obstacles,obstacles=(lower,))))
        n=decision_plan_from_g_event(bad.events['G1'],evidence=bad.evidence)
        down=assess_plan(a,n,allow_synthetic=True)
        self.assertEqual(down['synthetic_path_rr_classification'],'PROVED_NEGATIVE')
        self.assertIs(down['common_facts']['rr_current_net'],False)
        # The same numeric RR cannot become an actual proved negative.
        raw=deepcopy(n);raw.pop('formal_path_rr_evidence')
        actual=assess_plan(a,raw)
        self.assertEqual(actual['formal_path_rr_classification'],'UNKNOWN')
        self.assertIsNone(actual['common_facts']['rr_current_net']);self.assertIsNot(actual['eligible'],True)
        for changed in ('path_id','execution_binding_sha256','scope_sha256'):
            forged=deepcopy(p);r=forged['formal_path_rr_evidence'];r[changed]='other'
            r.pop('receipt_sha256')
            r['receipt_sha256']=hashlib.sha256(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
            plan=assess_plan(a,forged,allow_synthetic=True)
            self.assertFalse(plan['formal_path_rr_receipt_verified']);self.assertIsNone(plan['common_facts']['rr_current_net']);self.assertIsNot(plan['eligible'],True)
        print('SYNTHETIC_PLAN_JOIN_PASS_NEGATIVE_UNKNOWN_RESEALED_TAMPER_REJECTED')

    def test_orchestration_carries_price_free_summary(self):
        req=make();bars=req.frame.bars;cutoff=pd.Timestamp(req.cutoff);frames={'D1':bars};a=asset(req)
        e=envelope(False);timestamps=list(bars.index[-30:])
        e.update(instrument_id='G11',cutoff=cutoff.isoformat(),rules_hash='rules')
        e['calendar_evidence'].update(as_of=cutoff.isoformat(),expected_bar_ends=[t.isoformat()for t in timestamps])
        e['warmup_evidence'].update(first_bar_end=bars.index[0].isoformat(),last_bar_end=bars.index[-31].isoformat(),as_of=bars.index[-31].isoformat(),prefix_sha256=historical_prefix_digests(frames,bars.index[-31])['D1'])
        for step,t in zip(e['steps'],timestamps):
            bar=bars.loc[t];step.update(instrument_id='G11',as_of=t.isoformat(),prefix_sha256=historical_prefix_digests(frames,t)['D1'])
            step['bar']={'bar_end':t.isoformat(),'is_closed':True,**{k:float(bar[k])for k in ('open','high','low','close')}}
            for rec in step['strategy_evaluations'].values():rec['as_of']=t.isoformat()
        inv=CandidateInventory('G','G11',req.frame.snapshot_id,cutoff,'rules','synthetic_fixture',historical_prefix_digests(frames,cutoff),('D1',),('known','missing'),True,True,True)
        missing=replace(req,obstacles=replace(req.obstacles,complete=False))
        ctx=VerifiedAssetContexts(g_inventory=inv,g_candidates=(GCandidate('known',req),GCandidate('missing',missing)),first_run_replay=e)
        r=orchestrate_verified_asset(a,frames,snapshot_id=req.frame.snapshot_id,cutoff=cutoff,rules_hash='rules',contexts=ctx,synthetic_fixture=True)
        # Public baseline protects its pre-existing full-inventory gate:
        # a partial G inventory may retain separate path evidence but is not
        # admitted to the formal board.
        self.assertIsNot(r['asset_decision']['eligible'],True)
        self.assertEqual(len(r['formal_plans']),0)
        s=r['formal_rr_evidence_summary']
        self.assertEqual(s['classification_counts'],{})
        self.assertEqual(s['unadmitted_unknown_evidence_count'],2)
        self.assertEqual(s['unadmitted_synthetic_classification_counts'],{'QUALIFIED':1})
        self.assertFalse(s['actual_trade_qualification_granted'])
        stats=status_statistics([{**r['asset_decision'],'formal_rr_evidence_summary':s}])['global']['formal_path_rr_evidence']
        self.assertEqual(stats['scope_assets'],1)
        self.assertEqual(stats['admitted_path_classification_counts']['UNKNOWN'],0)
        self.assertEqual(stats['unadmitted_path_classification_counts']['UNKNOWN'],2)
        self.assertEqual(stats['admitted_path_classification_counts']['QUALIFIED'],0)
        # Independently complete inventory does admit the same verified math,
        # while formal actual classification stays UNKNOWN.
        only=replace(inv,candidate_ids=('known',))
        completed=replace(ctx,g_inventory=only,g_candidates=(GCandidate('known',req),))
        r=orchestrate_verified_asset(a,frames,snapshot_id=req.frame.snapshot_id,cutoff=cutoff,rules_hash='rules',contexts=completed,synthetic_fixture=True)
        self.assertTrue(r['asset_decision']['eligible'])
        self.assertEqual(r['formal_rr_evidence_summary']['classification_counts'],{'UNKNOWN':1})
        self.assertEqual(r['formal_rr_evidence_summary']['synthetic_classification_counts'],{'QUALIFIED':1})
        print('SYNTHETIC_ORCHESTRATED_COMPLETE_AND_PARTIAL_KEPT_SEPARATE')
