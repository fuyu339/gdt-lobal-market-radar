"""Synthetic full typed PA adapter -> orchestration lifecycle regression."""
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests import test_pa_typed_execution_clock as prior
from test_production_lifecycle_recovery import envelope as replay_fixture
from src.production.integration.runner import (PACandidate,CandidateInventory,VerifiedAssetContexts,orchestrate_verified_asset)
from src.production.integration.pa_adapter import historical_prefix_digests

class PADailyTypedArchive(TestCase):
    def fixture(self,terminal=False):
        case=prior.PATypedExecutionClock();original=case.fixture(100.45)
        frames,asset,h,ctx,i,cutoff,archive,cost=original; asset={**asset,'pool':'global'}
        direct=case.run_typed(original)
        if terminal:
            stop=next(p['stop'] for p in direct['result']['paths'] if p['path_id']=='E1'); sig=frames['D1'].index[i]
            middle=pd.DataFrame({'bid':[round(stop-.03,2)],'ask':[round(stop-.01,2)]},index=[sig+pd.Timedelta(minutes=4)])
            archive=replace(archive,quotes=pd.concat([archive.quotes,middle]).sort_index())
            direct=case.run_typed(original,quote=archive)
        bars=frames['D1']; e=replay_fixture(False); timestamps=list(bars.index[-30:])
        e.update(instrument_id='G04',cutoff=cutoff.isoformat(),rules_hash='rules')
        e['calendar_evidence'].update(as_of=cutoff.isoformat(),expected_bar_ends=[t.isoformat() for t in timestamps])
        warm=bars.index[-31];e['warmup_evidence'].update(first_bar_end=bars.index[0].isoformat(),last_bar_end=warm.isoformat(),as_of=warm.isoformat(),prefix_sha256=historical_prefix_digests(frames,warm)['D1'])
        for step,t in zip(e['steps'],timestamps):
            bar=bars.loc[t];step.update(instrument_id='G04',as_of=t.isoformat(),prefix_sha256=historical_prefix_digests(frames,t)['D1'])
            step['bar']={'bar_end':t.isoformat(),'is_closed':True,**{k:float(bar[k]) for k in ('open','high','low','close')}}
            for rec in step['strategy_evaluations'].values():rec['as_of']=t.isoformat()
        inv=CandidateInventory(method='PA',instrument_id='G04',snapshot_id='synthetic_snapshot',cutoff=cutoff,rules_hash='rules',evidence_id='synthetic_exhaustive_fixture',prefix_digests=historical_prefix_digests(frames,cutoff),covered_timeframes=('D1',),candidate_ids=('known',),exhaustive_verified=True,all_candidates_enumerated=True,point_in_time_revisions_verified=True)
        candidate=PACandidate('known',i,'long',ctx,h,'PINBAR',quote_archive=archive,timed_cost=cost)
        contexts=VerifiedAssetContexts(pa_inventory=inv,pa_candidates=(candidate,),first_run_replay=e)
        return frames,asset,cutoff,contexts,direct
    def run_fixture(self,fixture,synthetic=True):
        f,a,c,ctx,d=fixture
        return orchestrate_verified_asset(a,f,snapshot_id='synthetic_snapshot',cutoff=c,rules_hash='rules',contexts=ctx,synthetic_fixture=synthetic)
    def test_intermediate_protection_cannot_disappear_in_daily_consumer(self):
        fixture=self.fixture(True); direct=fixture[-1]; out=self.run_fixture(fixture)
        path=next(p for p in direct['result']['paths'] if p['path_id']=='E1')
        self.assertEqual(path['status'],'INVALID');self.assertEqual(out['causal_replay']['status'],'COMPLETED')
        diag=out['candidate_diagnostics'][0];self.assertEqual(next(p for p in diag['result']['paths'] if p['path_id']=='E1')['status'],'INVALID')
        self.assertEqual(diag['formal_path_rr_evidence']['E1']['synthetic_classification'],'UNKNOWN')
        self.assertIsNot(out['asset_decision']['eligible'],True)
        self.assertEqual(out['formal_rr_evidence_summary']['synthetic_classification_counts'].get('QUALIFIED',0),0)
    def test_clean_exact_archive_and_actual_gate_remain_separate(self):
        fixture=self.fixture();out=self.run_fixture(fixture)
        self.assertTrue(out['asset_decision']['eligible']);self.assertEqual(out['asset_decision']['display_plan']['path_id'],'E1')
        diag=out['candidate_diagnostics'][0];self.assertEqual(diag['formal_path_rr_evidence']['E1']['synthetic_classification'],'QUALIFIED')
        plan=next(p for p in diag['observed_plans'] if p['path_id']=='E1')
        self.assertIn('pa_execution_clock_sha256',plan['adapter_source_binding']);self.assertIsNone(plan['formal_path_rr_evidence']['formal_net_RR'])
        actual=self.run_fixture(fixture,False);self.assertEqual(actual['status'],'BLOCKED');self.assertFalse(actual['formal_plans'])
        self.assertFalse(actual['formal_rr_evidence_summary']['actual_trade_qualification_granted'])
    def test_explicit_market_cutoff_is_not_silently_replaced_by_decision_cutoff(self):
        f,a,c,ctx,d=self.fixture()
        bad=replace(ctx.pa_candidates[0],market_as_of=c+pd.Timedelta(seconds=1))
        result=self.run_fixture((f,a,c,replace(ctx,pa_candidates=(bad,)),d))
        diag=result['candidate_diagnostics'][0]
        self.assertEqual(diag['status'],'NOT_RUN');self.assertIn('ACTUAL_DECISION_CLOCK_INVALID',diag['reasons'])
        self.assertIsNot(result['asset_decision']['eligible'],True)
        incomplete=replace(ctx.pa_candidates[0],timed_cost=None)
        result=self.run_fixture((f,a,c,replace(ctx,pa_candidates=(incomplete,)),d))
        self.assertEqual(result['candidate_diagnostics'][0]['formal_path_rr_evidence']['E1']['synthetic_classification'],'UNKNOWN')
        self.assertIsNot(result['asset_decision']['eligible'],True)
