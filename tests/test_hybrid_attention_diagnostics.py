from copy import deepcopy
import unittest
from src.research_simplified import hybrid_attention_diagnostics as a
from src.research_simplified.hybrid_math import _interval
class Controls(unittest.TestCase):
    def fixture(self):
        t={k:None for k in a.T_KEYS};t['reaction']=50.
        atoms={'C':40.,'T':t,'R_structure':20.,'R_slope':None,'R_retracement':None}
        s=_interval([40.,_interval(list(t.values()),[.2]*5),_interval([20.,None,None],[.4,.3,.3])],[.4,.3,.3])
        return {'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','actual_order':False,'strategy':'G1',
                'components':{'attention':{'lower':s[0]/10,'upper':s[1]/10}},
                'conditional_local_evidence':{'attention_same_event':True,'attention_reason':'CONDITIONAL_SAME_CURRENT_EVENT','attention_atoms':atoms,'local_attention_interval':s}}
    def test_parity_and_unknown_counts(self):
        d=self.fixture();copy=deepcopy(d);r=a.summarize([d]);self.assertEqual(d,copy)
        row=r['by_strategy']['G1'];self.assertEqual(row['known_atom_occurrences']['reaction'],1)
        self.assertEqual(row['unknown_atom_occurrences']['R_retracement'],1)
        self.assertFalse(r['score_authority']);self.assertFalse(r['independent_attention_atom_proved'])
        self.assertNotIn('local_attention_interval',str(r))
    def test_wrong_interval_or_legacy_component_unproved(self):
        d=self.fixture();d['components']['attention']['upper']=9.
        self.assertEqual(a.identify(d),('LOCAL_ATTENTION_TRANSPORT_PARITY_UNPROVED',None))
        d=self.fixture();d['conditional_local_evidence']['attention_atoms']['C']=False
        self.assertEqual(a.identify(d)[0],'LOCAL_ATTENTION_ATOMS_UNAVAILABLE_OR_MALFORMED')
    def test_missing_scope_and_cross_strategy_unproved(self):
        d=self.fixture();d['strategy']='G5'
        self.assertEqual(a.identify(d)[0],'LOCAL_ATTENTION_SCOPE_UNBOUND')
        d=self.fixture();d['conditional_local_evidence']=None
        self.assertEqual(a.identify(d)[0],'LOCAL_ATTENTION_NOT_PROVED_OR_NOT_REQUESTED')
