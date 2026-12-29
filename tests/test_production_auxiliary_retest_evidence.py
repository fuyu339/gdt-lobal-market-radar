"""Causal immutable evidence versions, not automatic role eligibility."""
import unittest
import pandas as pd
from src.production.structure.automatic import calculate_automatic_structure
from src.production.structure.role_audit import audit_auxiliary_post_cross_evidence

def fixture():
    # Entirely synthetic raw path. First directional origin then actual
    # crossing, later confirmed inside-origin pivot and another breach.
    c=[100.]*26+[100.3,100.6,101.,100.8,99.2,100.5,100.8,100.6,100.5,
                 100.1,100.55,100.7,100.8,100.9,100.9,99.4,99.3,99.5,99.6]
    idx=pd.date_range("2020-01-01",periods=len(c),tz="UTC")
    f=pd.DataFrame(dict(open=c,high=[v+.1 for v in c],low=[v-.1 for v in c],close=c,
                        is_closed=True,instrument_id="SYNTH",source_id="SYNTHETIC_RETEST_UNIT"),index=idx)
    d=calculate_automatic_structure({"D1":f},idx[40],include_raw_evidence=True)
    z=next(z for z in d["raw_method_evidence"]["D1"]["impulse_origin"] if z.anchor_dates==(idx[25],))
    return f,z

class AuxiliaryRetestEvidenceTests(unittest.TestCase):
    def test_evidence_available_only_after_confirmed_pivot_and_reaction(self):
        f,z=fixture();before=audit_auxiliary_post_cross_evidence(f,f,z,"impulse_origin",as_of=f.index[36],instrument_id="SYNTH")
        after=audit_auxiliary_post_cross_evidence(f,f,z,"impulse_origin",as_of=f.index[40],instrument_id="SYNTH")
        self.assertFalse(any(v["anchor_index"]==35 for v in before.versions))
        same=[v for v in after.versions if v["anchor_index"]==35 and v["test_role"]=="support"]
        self.assertEqual(len(same),1);v=same[0]
        self.assertEqual(v["available_index"],37)
        self.assertEqual(v["last_observed_at"],v["available_at"])
        self.assertFalse(v["role_eligibility_verified"]);self.assertFalse(after.role_eligibility_verified)
    def test_versions_immutable_after_later_cross_and_future_perturbation(self):
        f,z=fixture()
        prior=audit_auxiliary_post_cross_evidence(f,f,z,"impulse_origin",as_of=f.index[40],instrument_id="SYNTH")
        later=audit_auxiliary_post_cross_evidence(f,f,z,"impulse_origin",as_of=f.index[-1],instrument_id="SYNTH")
        v=next(v for v in prior.versions if v["anchor_index"]==35 and v["test_role"]=="support")
        self.assertEqual(v,next(w for w in later.versions if w["evidence_version_id"]==v["evidence_version_id"]))
        self.assertEqual(next(s["state"] for s in later.current_version_states if s["evidence_version_id"]==v["evidence_version_id"]),"SUPERSEDED_BY_LATER_ADVERSE_CLOSE")
        altered=f.copy();altered.loc[altered.index>f.index[40],["open","high","low","close"]]*=2
        check=audit_auxiliary_post_cross_evidence(altered,altered,z,"impulse_origin",as_of=f.index[40],instrument_id="SYNTH")
        self.assertEqual(prior,check)
    def test_source_identity_mismatch_fails_closed(self):
        f,z=fixture()
        r=audit_auxiliary_post_cross_evidence(f,f.assign(instrument_id="OTHER"),z,"impulse_origin",as_of=f.index[40],instrument_id="SYNTH")
        self.assertEqual(r.state,"UNKNOWN");self.assertFalse(r.versions)
if __name__=="__main__":unittest.main()
