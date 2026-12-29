"""Typed source archive, not caller-provided endpoints, controls PA lifecycle."""
from copy import deepcopy
from hashlib import sha256
import json
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests import test_pa_typed_execution_clock as prior
from src.production.integration.automatic_strategy import _pa_live_quote_suffix,TimedCostInput
from src.production.integration.pa_adapter import evaluate_pa_adapter
from tests import test_pa_verified_live_quote_path_1345 as live_fixture
from src.production.integration.formal_rr_join import verify_join_for_plan
from src.production.decisions import assess_plan

class TypedArchiveLifecycle(TestCase):
    def test_archived_intermediate_stop_or_target_cannot_be_hidden_by_missing_or_forged_suffix(self):
        t=prior.PATypedExecutionClock()
        original=t.fixture(100.45)
        f,a,h,c,i,cut,arch,cost=original
        initial=t.run_typed(original)
        p=next(x for x in initial['result']['paths'] if x['path_id']=='E1')
        self.assertEqual(p['status'],'CURRENT')
        self.assertEqual(initial['formal_path_rr_evidence']['E1']['synthetic_classification'],'QUALIFIED')
        sig=f['D1'].index[i]
        clean=_pa_live_quote_suffix(arch.quotes,arch,sig,sig,cut)
        for boundary,expected,reason in ((p['stop'],'INVALID','VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED'),
                                         (p['target'],'COMPLETED','VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED')):
            pair=(round(boundary-.03,2),round(boundary-.01,2)) if expected=='INVALID' else (round(boundary+.01,2),round(boundary+.03,2))
            q=pd.concat([arch.quotes,pd.DataFrame({'bid':[pair[0]],'ask':[pair[1]]},index=[sig+pd.Timedelta(minutes=4)])]).sort_index()
            typed=replace(arch,quotes=q)
            exact=_pa_live_quote_suffix(q,typed,sig,sig,cut)
            for tape in (None,clean,exact):
                with self.subTest(expected=expected,caller_tape=tape is not None,matching=tape==exact):
                    out=t.run_typed(original,quote=typed,context=replace(c,live_quote_path=tape))
                    path=next(x for x in out['result']['paths'] if x['path_id']=='E1')
                    self.assertEqual((path['status'],path['reason']),(expected,reason))
                    self.assertIsNone(path['rr_net'])
                    self.assertEqual(out['formal_path_rr_evidence']['E1']['synthetic_classification'],'UNKNOWN')
                    self.assertEqual(path['life'][-1]['quote_path_sha256'],exact.evidence_sha256)

    def test_clean_archive_generates_bound_suffix_before_formal_gate(self):
        t=prior.PATypedExecutionClock();fixture=t.fixture(100.45)
        f,a,h,c,i,cut,arch,cost=fixture
        r=t.run_typed(fixture)
        plan=next(p for p in r['observed_plans'] if p['path_id']=='E1')
        receipt=plan['pa_execution_clock_evidence'];self.assertEqual(receipt['lane'],'SYNTHETIC_ONLY')
        self.assertEqual(receipt['live_quote_path_sha256'],plan['adapter_source_binding']['live_quote_path_receipt']['evidence_sha256'])
        self.assertTrue(verify_join_for_plan(plan,allow_synthetic=True)['gate'])
        self.assertTrue(assess_plan(a,plan,allow_synthetic=True)['eligible'])
        self.assertIsNone(verify_join_for_plan(plan)['gate'])
        q=deepcopy(plan)
        q['adapter_source_binding']['live_quote_path_receipt']['evidence_sha256']='a'*64
        q['execution_binding']['source']=q['adapter_source_binding']
        j=q['formal_path_rr_evidence']
        def seal(value):return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False,default=str).encode()).hexdigest()
        j['execution_binding_sha256']=seal(q['execution_binding'])
        j['receipt_sha256']=seal({k:v for k,v in j.items() if k!='receipt_sha256'})
        self.assertIsNone(verify_join_for_plan(q,allow_synthetic=True)['gate'])

    def test_mirrored_short_archive_controls_terminal_ordering(self):
        f,a,h,c,i,cut,when,bid,ask,archive,_,path=live_fixture.PALiveQuotePathTests().case('short')
        sig=f['D1'].index[i]
        clean=pd.DataFrame([(bid,ask),(bid,ask)],columns=['bid','ask'],index=[when,cut])
        fake=_pa_live_quote_suffix(clean,archive,sig,sig,cut)
        mid=sig+pd.Timedelta(minutes=4)
        pair=(round(path['stop']+.01,2),round(path['stop']+.03,2))
        q=pd.concat([clean,pd.DataFrame([pair],columns=['bid','ask'],index=[mid])]).sort_index()
        typed=replace(archive,quotes=q)
        r=evaluate_pa_adapter(f,a,'synthetic_snapshot',i,'short',replace(c,live_quote_path=fake),h,as_of=cut,
                              synthetic_fixture=True,quote_archive=typed,timed_cost=TimedCostInput(c.cost_basis,sig,cut,cut))
        p=next(x for x in r['result']['paths'] if x['path_id']=='E1')
        self.assertEqual(p['status'],'INVALID')
        self.assertEqual(p['reason'],'VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED')
        self.assertIsNone(p['rr_net'])
        self.assertEqual(r['formal_path_rr_evidence']['E1']['synthetic_classification'],'UNKNOWN')
