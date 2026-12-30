"""Current PA E1 mapping uses original first-quote replay and all siblings."""
import unittest
from copy import deepcopy
from dataclasses import replace
from tests import test_pa_e1_lifecycle_bridge as e1_fixture
from src.production.integration.pa_historical_lifecycle import birth_pa_paths
from src.production.integration.pa_e1_lifecycle import replay_pa_e1
from src.production.integration.pa_adapter import evaluate_pa_adapter
from src.production.integration.current_event_candidate_v2 import _pa_e1_binding,_pa_active_paths,map_actual_pa_candidate
from src.production.integration.formal_v2_transport import PreparedRequest
from src.production.decisions import assess_plan

class TestCurrentPAE1CandidateV2(unittest.TestCase):
    def fixture(self):
        f,a,h,c,s,sig,k,q=e1_fixture.PaE1Bridge().setup()
        # Lower barrier is inside all frozen entry anchors' original 4ATR
        # scopes; first legal quote gives positive net RR. No other current
        # execution sibling is fabricated, all are known waiting/invalid.
        h=replace(h,obstacles=(replace(h.obstacles[0],lower=102.6,upper=102.8),))
        q.loc[:,'bid']=100.08;q.loc[:,'ask']=100.10
        d=e1_fixture.quote_decision(f,c,sig,k,q)
        cc=replace(d.context,atr20_before=None,atr20_verified=None,midpoint_structure_proven=None)
        raw=evaluate_pa_adapter(f,a,s.snapshot_id,s.signal_idx,s.direction,cc,h,as_of=k,
            pattern_name=s.rule,synthetic_fixture=True,quote_archive=d.quote_archive,timed_cost=d.timed_cost)
        birth=birth_pa_paths(f,a,s,c,h,synthetic_fixture=True)
        replay=replay_pa_e1(f,a,s,c,h,(d,),synthetic_fixture=True)
        p=next(x for x in raw['observed_plans'] if x['path_id']=='E1')
        return f,a,h,c,s,sig,k,d,raw,birth,replay,p

    def test_same_original_first_quote_current_and_all_known_sibling_scope(self):
        f,a,h,c,s,sig,k,d,raw,birth,replay,p=self.fixture()
        self.assertEqual(raw['status'],'RUN');self.assertEqual(p['status'],'ELIGIBLE')
        self.assertTrue(assess_plan(a,p,allow_synthetic=True)['eligible'])
        self.assertFalse(assess_plan(a,p)['eligible'])
        self.assertIsNone(birth['pending_e1']['entry'])
        _pa_e1_binding(s,birth['pending_e1'],replay,p,raw['result'],sig,k,len(f['D1'])-1,synthetic=True)
        born={e['frozen']['path_id']:e for e in birth['births']};born['E1']=birth['pending_e1']
        active=_pa_active_paths(raw['observed_plans'],born,{'E1':(d,)})
        self.assertEqual(set(active),{'E1'})
        self.assertTrue(all(x['status'] in ('WAIT_ENTRY','INVALID') for x in raw['observed_plans'] if x['path_id']!='E1'))
        self.assertNotIn('E8',active)
        self.assertFalse(replay['observed_quote_clock_verified']);self.assertIsNone(replay['actual_fill'])
        print('E1_CURRENT_ORIGINAL_FIRST_ACTUAL_QUOTE_SHAPE_ALL_8_FORMAL_SIBLINGS_KNOWN_SYNTHETIC_ONLY')

    def test_missing_first_quote_or_sibling_and_resealed_identity_cannot_map(self):
        f,a,h,c,s,sig,k,d,raw,birth,replay,p=self.fixture()
        for bad in ({**replay,'canonical_e1_child_id':'forged'}, {**replay,'terminal_or_censored':True},
                    {**replay,'observations':[]},replay_pa_e1(f,a,s,c,h,(),synthetic_fixture=True)):
            with self.assertRaisesRegex(ValueError,'CURRENT_LIFECYCLE_UNVERIFIED'):
                _pa_e1_binding(s,birth['pending_e1'],bad,p,raw['result'],sig,k,len(f['D1'])-1,synthetic=True)
        wrong=deepcopy(p);wrong['planned_entry']+=.01
        with self.assertRaisesRegex(ValueError,'FIRST_EXECUTABLE_QUOTE_OR_RECEIPT_MISMATCH'):
            _pa_e1_binding(s,birth['pending_e1'],replay,wrong,raw['result'],sig,k,len(f['D1'])-1,synthetic=True)
        born={e['frozen']['path_id']:e for e in birth['births']};born['E1']=birth['pending_e1']
        wrong=deepcopy(raw['observed_plans']);next(p for p in wrong if p['path_id']=='E2')['status']='UNKNOWN'
        for plans,paths in ((raw['observed_plans'],{}),(wrong,{'E1':(d,)})):
            with self.assertRaisesRegex(ValueError,'ACTIVE_OR_UNRESOLVED_SIBLING_NOT_MAPPED'):
                _pa_active_paths(plans,born,paths)
        fake=PreparedRequest(None,f,a,'PA',signal_idx=s.signal_idx,direction=s.direction,context=d.context,historical=h,as_of=k,
                             quote_archive=d.quote_archive,timed_cost=d.timed_cost,synthetic=True)
        out=map_actual_pa_candidate(s,fake,frames=f,asset=a,cutoff=k,freshness_evidence=None,path_requests={'E1':(fake,)})
        self.assertIsNone(out['candidate']);self.assertFalse(out['formal_A_board_complete'])
        self.assertFalse(out['actual_current_event_verified'])
        print('E1_MISSING_CURRENT_PACKET_QUOTE_ID_OR_OTHER_UNRESOLVED_SIBLING_REJECTED_NO_ACTUAL_CANDIDATE')
