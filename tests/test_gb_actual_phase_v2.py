import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS
import pandas as pd
from test_production_g import gb_rows,toframe
from src.production.integration.historical_inventory import CandidateSlot,_digest
from src.production.integration.formal_v2_clock import V2SnapshotClockEvidence,V2Zone
from src.production.integration.gb_actual_phase_v2 import project_actual_gb
from src.production.structure.formal_obstacle_v2 import PERIODS

P='src.production.integration.gb_actual_phase_v2.'
class ActualGBTests(unittest.TestCase):
    def setup_case(self):
        b=toframe(gb_rows()+[[101.5,102.2,101.1,101.8]]*6);b.index=b.index.tz_localize('UTC')
        b['bar_start']=b.index-pd.Timedelta(hours=23); b['is_closed']=True
        i=45; t=b.index; rules='test-only'
        payload=['G','TEST','test-snap','D1',t[i].isoformat(),rules,'long','G3',t[i-1].isoformat(),'z',1]
        slot=CandidateSlot(_digest(payload),'G','TEST','test-snap','D1',t[i].isoformat(),rules,'long','G3',i,i,
              t[i-1].isoformat(),'prior','signal',{'D1':'p'},{'D1':'s'},'z',1,'zoneproof')
        clocks={}
        for dt in t[i-1:]:
            u=NS(root=NS(lane='ACTUAL_REVIEW_ONLY',rules_hash=rules))
            clocks[dt.isoformat()]=V2SnapshotClockEvidence(u,'TEST_ONLY',None,'test',dt,b'', 'test',None,None)
        z=V2Zone('z',1,'D1','resistance',99.5,100,4,True,t[40],t[40],'p',4.5,('horizontal',))
        member=NS(stable_id='z',version=1,active=True,conversion=None,role='resistance',known_at=t[i-1])
        origin=NS(evidence_reference='prior',prefix_digests={'D1':'p'},zones=[z],zone_proof_id=lambda k:'zoneproof',universe=NS(members=[member]))
        signal=NS(evidence_reference='signal',prefix_digests={'D1':'s'},universe=NS())
        obs=[('target',(110,110.4),'resistance',4,'horizontal',t[40],t[40])]
        snaps=[origin,signal]+[NS(evidence_reference='test-only')]*(len(clocks)-2)
        return slot,{p:b for p in PERIODS},clocks,snaps,obs,t[-1]
    def test_reject_missing_or_synthetic_clock(self):
        slot,f,c,s,o,latest=self.setup_case()
        self.assertEqual(project_actual_gb(slot,f,{},latest_decision_at=latest)['reason'],'ACTUAL_EACH_CLOSED_ROOT_TYPED_CLOCK_REQUIRED')
        next(iter(c.values())).universe.root.lane='SYNTHETIC_ONLY'
        with patch(P+'verify_actual_clock') as verify:
            a=project_actual_gb(slot,f,c,latest_decision_at=latest)
            self.assertEqual(a['reason'],'ACTUAL_GB_TYPED_REVIEW_REQUIRED');verify.assert_not_called()
    def test_mock_verified_owner_calls_same_original_kernel(self):
        # Only a boundary unit test: mock trusted verifier and database tick.
        # Does not constitute actual admission, actual source or clock proof.
        slot,f,c,s,o,latest=self.setup_case()
        with patch(P+'verify_actual_clock',side_effect=s) as verify,patch(P+'_rows',return_value=o),patch(P+'_source_tick',return_value=({'symbol':'XAU/USD'},.01)):
            a=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertTrue(a['actual_clock_binding_verified'],a['reason'])
        self.assertEqual(verify.call_count,len(c));self.assertEqual(a['phase_projection']['confirmed_age'],6)
        self.assertEqual(a['phase_projection']['status'],'EXPIRED');self.assertIsNone(a['actual_fill']);self.assertIsNone(a['formal_trade_eligible'])
        self.assertTrue(all(x['market_as_of']==pd.Timestamp(k) for x,k in zip([v.kwargs for v in verify.call_args_list],c)))
        with patch(P+'verify_actual_clock',side_effect=[s[0],None]) as reject:
            r=project_actual_gb(slot,f,c,latest_decision_at=latest)
        self.assertEqual(r['reason'],'ACTUAL_GB_ROOT_SOURCE_CALENDAR_OR_CLOCK_UNVERIFIED');self.assertEqual(reject.call_count,2)
if __name__=='__main__':unittest.main()
