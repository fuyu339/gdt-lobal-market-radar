from unittest import TestCase
from dataclasses import replace
from copy import deepcopy
import numpy as np,pandas as pd
from tests.test_hybrid_conditional_plan import fixture
from src.research_simplified.hybrid_current_kernel import _frame_digest
from src.research_simplified.hybrid_g3456_kernel import PrefixCache,Scope
from src.research_simplified.hybrid_nonhorizontal_roles import inventory_handoff
from src.research_simplified.hybrid_seven_obstacle_inventory import compile_inventory
from src.research_simplified.hybrid_native_conversion_obstacles import CONVERSION_SCOPE,exact_native_h4_conversion,valid_conversion_transport
from src.research_simplified.hybrid_known_seven_path_reference import calculate
from src.research_simplified.hybrid_conditional_plan import build
from src.research_simplified.hybrid_math import digest,_stamp

def ledger_fixture():
    """Deterministic synthetic repeated resistance, then breakout/retest."""
    wave=[98.,98.5,99.,99.6,99.1,98.6,98.2,98.]
    close=np.asarray(wave*9+[101.,101.2,101.,100.3,101.,100.8,100.7,99.,98.5]+wave*10)
    return pd.DataFrame(dict(open=close-.05,high=close+.4,low=close-.4,close=close,is_closed=True),
                        index=pd.date_range("2020-01-01",periods=len(close),freq="4h",tz="UTC"))

class NativeConversionDailyTests(TestCase):
    @classmethod
    def setUpClass(cls):
        f=ledger_fixture().iloc[:76];h=_frame_digest(f)[1];scope=Scope('SYNTHETIC_NATIVE_CONVERSION','SYNTHETIC_FIXTURE','H4','2021-01-01T00:00:00+00:00',h)
        cls.cache=PrefixCache(f,scope);_,roles=inventory_handoff(cls.cache,synthetic=True,return_private_details=True)
        cls.old=compile_inventory(cls.cache,roles,synthetic=True);cls.before=len(cls.cache.cache)
        cls.new=compile_inventory(cls.cache,roles,synthetic=True,v2_role_conversion=True)
        cls.newroles=[r for r in cls.new['known_geometry']if r.get('obstacle_kind')=='role_conversion']
    def test_real_synthetic_native_role_event_ledger_and_legacy_unchanged(self):
        self.assertEqual(len(self.cache.cache),self.before)
        self.assertEqual(len(self.newroles),15)
        self.assertEqual(len({r['conversion_evidence']['retest_source_event_id']for r in self.newroles}),1)
        self.assertEqual(len({r['conversion_evidence']['retest_zone_event_id']for r in self.newroles}),15)
        self.assertTrue(all(valid_conversion_transport(r,self.new) and r['formal']is None and not r['conversion_evidence']['independent_star_credit'] for r in self.newroles))
        self.assertFalse(any(r.get('obstacle_kind')=='role_conversion'for r in self.old['known_geometry']))
        self.assertEqual({digest(r['identity'])for r in self.old['known_geometry']},{digest(r['identity'])for r in self.new['known_geometry']})
        root,oracle,audits=self.cache.root(len(self.cache.frame)-1)
        row=next(x for x in root[0]if x['zone'].zone_id==self.newroles[0]['identity'][1] and x['method']=='horizontal')
        a=audits[row['zone']];bad=replace(a,event_path=a.event_path[:-1])
        result,_=exact_native_h4_conversion(self.cache.frame,row,bad,oracle[2]['horizontal'],self.newroles[0]['identity'],self.cache.scope,synthetic=True)
        self.assertIsNone(result)
        result,_=exact_native_h4_conversion(self.cache.frame,row,a,oracle[2]['horizontal'],self.newroles[0]['identity'],replace(self.cache.scope,timeframe='D1'),synthetic=True)
        self.assertIsNone(result)
    def test_conditional_short_path_and_witness_binding(self):
        inv=self.new;w=next(q for q in self.newroles if q['role']=='support');raw=next(q for q in inv['raw_geometry_in_memory']if digest(q['identity'])==digest(w['identity']))
        d=fixture();d.update(snapshot_id=inv['snapshot_id'],instrument_id=inv['instrument_id'],execution_period='H4',direction='short',current_market_label=inv['current_market_label'],B_nominal_observation=inv['current_market_label'],reference_current_close=103.,conditional_model_protection=108.)
        o=d['stage_proof_ownership'];o['snapshot_id']=d['snapshot_id'];atoms=o['atoms']
        atoms['pa_standard_shape'][0]['observation_material']['evidence']['bars']=[[d['current_market_label'],*[x.hex()for x in (104.,105.,102.,103.)]]]
        prot=atoms['protection_valid'][0]['observation_material']['evidence'];prot.update(conditional_model_protection=108.,tick_basis='EXPLICIT_CONDITIONAL_TICK',conditional_target_buffer_basis={'tick_size':.01,'atr_prior':2.,'target_buffer':.1});d['conditional_reference']=dict(prot)
        for group in atoms.values():
            for a in group:a['observation_material']['source_frame_sha256']=inv['source_frame_sha256'];a['observation']=digest(a['observation_material'])
        o['ownership_sha256']=digest({k:v for k,v in o.items()if k!='ownership_sha256'});d['conditional_plan']=build(d)
        scoped={**inv,'known_geometry':[w],'raw_geometry_in_memory':[raw]}
        result=calculate(d,scoped)
        self.assertTrue(result['paths']);self.assertTrue(all(x.get('nearest_known_obstacle_kind')=='role_conversion' and x['gross_scenario_RR']>0 for x in result['paths']))
        self.assertIsNone(result['net_RR']);self.assertIsNone(result['formal_trade_eligible']);self.assertFalse(result['score_authority'])
        bad=deepcopy(w);bad['conversion_evidence']['instrument_id']='OTHER';bad['proof_id']=digest(bad['conversion_evidence'])
        with self.assertRaisesRegex(ValueError,'KNOWN_SEVEN_PATH_ROLE_BINDING'):calculate(d,{**scoped,'known_geometry':[bad]})
