"""Actual frozen PA code on synthetic-only historical evidence. No API."""
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from tests.test_production_pa_adapter import setup
from src.production.__main__ import rule_hash
from src.production.integration.historical_inventory import CandidateSlot,VerifiedCalendar,_digest
from src.production.integration.pa_adapter import historical_prefix_digests
from src.production.integration.pa_historical_lifecycle import birth_pa_paths,replay_pa_closes,PAClosedStep
from src.production.integration.automatic_strategy import QuoteArchiveInput,TimedCostInput
from src.production.pa import EntryEvidence
from src.production.lifecycle import make_event,DEFAULT_TTL


def fixture():
    f,a,h,c,i,_=setup()
    # Nonzero valid geometry with independently re-computed prior ATR.
    f['D1'].iloc[:76,f['D1'].columns.get_loc('high')]=101.4
    f['D1'].iloc[:76,f['D1'].columns.get_loc('low')]=100.6
    prior=h.prior_as_of.isoformat();signal=h.signal_as_of.isoformat();rules=rule_hash()
    h=replace(h,prior_prefix_digests=historical_prefix_digests(f,prior),
              signal_prefix_digests=historical_prefix_digests(f,signal),
              obstacles=(replace(h.obstacles[0],lower=103.2,upper=103.4),),
              evidence_reference=_digest(['prior-evidence','signal-evidence']))
    slot=CandidateSlot(_digest(['PA','G04',h.snapshot_id,'D1',signal,rules,'long','PINBAR',prior,h.zone.zone_id,h.zone.zone_version]),
        'PA','G04',h.snapshot_id,'D1',signal,rules,'long','PINBAR',i,i,prior,'prior-evidence','signal-evidence',
        h.prior_prefix_digests,h.signal_prefix_digests,h.zone.zone_id,h.zone.zone_version,'synthetic-zone-freeze')
    return f,a,h,c,slot


def append(f,values):
    prev=f['D1'].index[-1];end=prev+pd.Timedelta(days=1)
    row=f['D1'].iloc[-1:].copy();row.index=pd.DatetimeIndex([end])
    row['bar_start']=prev;row['bar_end']=end;row['published_at']=end
    row[['open','high','low','close']]=values
    return {**f,'D1':pd.concat([f['D1'],row])}


def step(f,**kwargs):
    end=f['D1'].index[-1]
    cal=VerifiedCalendar('G04','D1',end,tuple(f['D1'].index),'synthetic-cal','synthetic_source',True,True,True)
    return PAClosedStep(f,cal,end,**kwargs)


def entry_step(f,c):
    sig=f['D1'].index[-1]
    ff=append(f,[100.4,100.8,100.2,100.6])
    end=ff['D1'].index[-1];ref=sig+pd.Timedelta(minutes=2)
    qp=pd.DataFrame({'bid':[100.50,100.50],'ask':[100.52,100.52]},index=[ref,end])
    qa=QuoteArchiveInput(qp,'G04','D1','synthetic_source','SYNTHETIC',sig,end,end,True,True)
    tc=TimedCostInput(c.cost_basis,sig,end,end)
    qc=replace(c,quote=replace(c.quote,buy=100.52,sell=100.50,observed_at=end),
        path_references={'E2':EntryEvidence(100.52,ref,'synthetic_source',True,True)},
        atr20_before=None,atr20_verified=None,analysis_cutoff=end)
    return step(ff,quote_context=qc,quote_archive=qa,timed_cost=tc)


class PaHistoricalLifecycleBridge(TestCase):
    def birth(self):
        f,a,h,c,s=fixture()
        r=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        self.assertEqual(r['status'],'PARTIAL_TECHNICAL_PATH_BIRTHS',r)
        return f,a,h,c,s,r

    def replay(self,f,a,h,c,s,steps):
        return replay_pa_closes(f,a,s,c,h,steps,path_id='E2',synthetic_fixture=True)

    def test_original_birth_identity_future_quote_not_used_and_actual_lane_blocked(self):
        f,a,h,c,s,r=self.birth()
        changed=replace(c,quote=replace(c.quote,buy=999.,sell=998.),path_references={},cost_win=77.,atr20_before=500.)
        self.assertEqual(birth_pa_paths(f,a,s,changed,h,synthetic_fixture=True),r)
        e=r['births'][0]
        self.assertEqual(e,make_event(instrument='G04',timeframe='D1',zone_id=s.zone_id,strategy='PA_E2',
            direction='long',signal_time=s.cutoff,frozen=e['frozen'],ttl=DEFAULT_TTL['PA_WAIT_ENTRY'],status='WAIT_ENTRY'))
        self.assertEqual(e['frozen']['zone_version'],s.zone_version)
        parent=make_event(instrument='G04',timeframe='D1',zone_id=s.zone_id,strategy='PA',
            direction='long',signal_time=s.cutoff,frozen={},ttl=DEFAULT_TTL['PA_WAIT_ENTRY'],status='SIGNAL')
        self.assertEqual(r['canonical_pa_signal_event_id'],parent['event_id'])
        self.assertEqual(e['frozen']['canonical_pa_signal_event_id'],parent['event_id'])
        self.assertIsNone(r['formal_eligible']);self.assertIsNone(r['formal_net_RR'])
        self.assertEqual(r['unmapped_paths']['E1'],'FIRST_ACTUAL_QUOTE_NOT_KNOWN_AT_BIRTH')
        self.assertEqual(r['unmapped_paths']['E8_E5'],'OCO_OBSERVATION_ONLY')
        self.assertEqual(birth_pa_paths(f,a,s,c,h,known_at=s.cutoff)['reason'],'PA_ACTUAL_SIGNAL_DECISION_CLOCK_REQUIRED')
        self.assertEqual(birth_pa_paths(f,a,replace(s,zone_version=2),c,h,synthetic_fixture=True)['status'],'NOT_RUN')
        print('PA_SYNTHETIC_FROZEN_BIRTH_COUNT',len(r['births']),'E1_E8_PA_PLUS_NOT_PROMOTED')

    def test_three_bar_wait_and_ambiguous_or_missing_entry_proof(self):
        f,a,h,c,s,r=self.birth();ff=f;steps=[]
        for _ in range(4):
            ff=append(ff,[100.3,100.4,100.1,100.3]);steps.append(step(ff))
        z=self.replay(f,a,h,c,s,steps)
        self.assertEqual((z['event']['status'],z['event']['age']),('EXPIRED',3),z)
        unknown=self.replay(f,a,h,c,s,[step(append(f,[100.4,100.8,100.2,100.6]))])
        self.assertEqual(unknown['reason'],'PA_ENTRY_TOUCH_WITHOUT_TYPED_QUOTE_PATH')
        self.assertIsNone(unknown['formal_eligible'])
        ambiguous=self.replay(f,a,h,c,s,[step(append(f,[100.4,104.,98.,100.6]))])
        self.assertEqual(ambiguous['event']['status'],'PATH_UNKNOWN')
        self.assertIsNone(ambiguous['formal_eligible'])

    def test_sixth_bar_first_target_or_expiry_original_engine_lifecycle(self):
        f,a,h,c,s,r=self.birth()
        one=entry_step(f,c);z=self.replay(f,a,h,c,s,[one])
        self.assertEqual(z['event']['status'],'ELIGIBLE',z);self.assertTrue(z['entry_clock_receipt_sha256'])
        self.assertIsNone(z['formal_eligible']);self.assertIsNone(z['formal_net_RR'])
        self.assertIsNone(z['event']['actual_fill'])
        for target_on_sixth,expected in ((False,'EXPIRED'),(True,'COMPLETED')):
            with self.subTest(target_on_sixth=target_on_sixth):
                ff=one.frames;steps=[one]
                for i in range(2,8):
                    vals=[100.6,103.4 if i==6 and target_on_sixth or i==7 else 101.,100.4,100.7]
                    ff=append(ff,vals);steps.append(step(ff))
                final=self.replay(f,a,h,c,s,steps)
                self.assertEqual((final['event']['status'],final['event']['age'],final['event']['confirmed_age']),(expected,6,6),final)
                self.assertEqual(final['event']['history'][-1]['history_freshness'],1)
                self.assertEqual(final['event']['last_bar_time'],steps[5].frames['D1'].index[-1].isoformat())
                self.assertEqual(final['PA_plus_e'],'TRUE')
                self.assertEqual(final['PA_plus'],'NOT_RUN_FULL_ENHANCEMENT_AND_NET_RR_REQUIRED')
        print('PA_SYNTHETIC_THIRD_WAIT_SIXTH_TRACK_TERMINAL_TARGET_AND_EXPIRY_PASS')

    def test_gap_revised_prior_close_later_quote_do_not_backfill(self):
        f,a,h,c,s,r=self.birth()
        one=entry_step(f,c)
        missing=step(append(one.frames,[100.6,101.,100.4,100.7]))
        z=self.replay(f,a,h,c,s,[missing]);self.assertEqual(z['reason'],'PA_GAP_OR_MORE_THAN_ONE_EXPECTED_BAR')
        ff={**missing.frames,'D1':missing.frames['D1'].copy()}
        ff['D1'].loc[one.frames['D1'].index[-1],'close']=100.59
        z=self.replay(f,a,h,c,s,[one,step(ff)])
        self.assertEqual(z['reason'],'PA_PRIOR_TRANSITION_PREFIX_REVISED_NO_REPLAY')
        # Later proof cannot replace an already missing first decision.
        z=self.replay(f,a,h,c,s,[step(one.frames),missing])
        self.assertEqual(z['reason'],'PA_ENTRY_TOUCH_WITHOUT_TYPED_QUOTE_PATH')
