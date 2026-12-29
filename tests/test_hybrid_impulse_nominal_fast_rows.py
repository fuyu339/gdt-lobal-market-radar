"""Exact receipt parity for nominal H4 only; no source data or authorization."""
from contextlib import ExitStack
from unittest.mock import patch
import unittest
import pandas as pd
from tests.test_hybrid_nonhorizontal_roles import dynamic_fixture,impulse_fixture,scope
from src.research_simplified import hybrid_nonhorizontal_roles as roles
from src.production.structure import reviewer,section_12_4_completion as completion,impulse_position_evidence as position

MODULES=(reviewer,completion,position)

class NominalH4FastRows(unittest.TestCase):
    def audit(self,f,*,legacy=False):
        exact=roles.audit_impulse_auxiliary_role
        receipts=[]
        def capture(*a,**kw):
            r=exact(*a,**kw);receipts.append(r);return r
        with ExitStack() as stack:
            if legacy:
                for m in MODULES:
                    stack.enter_context(patch.object(m,'_nominal_h4_fast_rows',return_value=False))
            stack.enter_context(patch.object(roles,'audit_impulse_auxiliary_role',side_effect=capture))
            out=roles.impulse_current(f,scope(f),synthetic=True)
        return out,receipts

    def test_receipts_and_role_ids_equal(self):
        # Existing fixed synthetic dynamic geometry (18 candidate audits)
        # and positive role teaching fixture; no sample tuning.
        for f in (dynamic_fixture(),impulse_fixture()):
            old,old_receipts=self.audit(f,legacy=True)
            new,new_receipts=self.audit(f)
            self.assertEqual(old,new)
            self.assertEqual(old_receipts,new_receipts)
            self.assertGreater(len(new_receipts),0)
        self.assertTrue(new[0])
        self.assertTrue(any(r.get('role_early_prefix_verified') is True for r in new_receipts))

    def test_fast_path_scope_and_rejected_rows(self):
        f=impulse_fixture()
        starts=f.index;ends=starts+pd.Timedelta(hours=4);f.index=ends
        f['bar_start']=starts;f['bar_end']=ends;f['instrument_id']='SYNTHETIC_T';f['source_id']='SYNTHETIC_S'
        f['timeframe']='H4'
        self.assertTrue(reviewer._nominal_h4_fast_rows(f))
        self.assertTrue(reviewer.prefix(f,ends[-1],'SYNTHETIC_T').equals(f))
        for field,value in [('open',-1.),('high',0.1),('low',float('nan')),('is_closed',False)]:
            bad=f.copy();bad.loc[ends[-1],field]=value
            self.assertTrue(reviewer._nominal_h4_fast_rows(bad))
            for legacy in (False,True):
                with patch.object(reviewer,'_nominal_h4_fast_rows',return_value=False) if legacy else ExitStack():
                    with self.assertRaisesRegex(ValueError,'invalid OHLC/closed'):
                        reviewer.prefix(bad,ends[-1],'SYNTHETIC_T')
        for column,value in [('published_at',ends),('revision',0),('retrieved_at',ends),('unrecognized',True)]:
            other=f.assign(**{column:value})
            self.assertFalse(reviewer._nominal_h4_fast_rows(other))
        self.assertFalse(reviewer._nominal_h4_fast_rows(f.assign(timeframe='D1')))
        self.assertFalse(reviewer._nominal_h4_fast_rows(f.assign(open=f.open.astype('float32'))))

if __name__=='__main__': unittest.main()
