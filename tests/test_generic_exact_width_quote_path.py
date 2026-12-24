"""Independent, standalone synthetic QA for exact fusion cap and quote suffix.

No calendar, private source, strategy grant, credentials or data fixtures.
The caller's closed-bar precedence and complete PA/G integration are outside
this component test. Neither helper grants fill or formal qualification.
"""
import math
from fractions import Fraction
from dataclasses import replace
from types import SimpleNamespace
import unittest
import pandas as pd

from src.production.structure.geometry_width import represented_span_within
from src.production.structure.density_width_evidence import (
    density_grid_width_witness, density_grid_representation_discrepancy, _digest,
)
from src.production.lifecycle.live_quote_path import (
    VerifiedLiveQuotePath, live_quote_path_digest, review_live_quote_path,
)

class GenericExactWidth(unittest.TestCase):
    def test_represented_equality_uses_exact_input_not_rounded_subtraction(self):
        for lo,hi,atr in [(3*2.**-55,1.,math.nextafter(1.,0.)),
                           (-2.**-54,1.,1.)]:
            with self.subTest(lo=lo,hi=hi,atr=atr):
                self.assertEqual(hi-lo,atr)
                self.assertGreater(Fraction.from_float(hi)-Fraction.from_float(lo),
                                   Fraction.from_float(atr))
                self.assertFalse(represented_span_within(lo,hi,atr))
        self.assertTrue(represented_span_within(1.,2.,1.))
        self.assertTrue(represented_span_within(1.,math.nextafter(2.,0.),1.))
        self.assertFalse(represented_span_within(1.,math.nextafter(2.,math.inf),1.))

    def test_exact_independent_oracle_at_scale_and_invalid(self):
        for exponent in (-100,-30,0,30,100):
            lo=math.ldexp(3.,exponent-2); hi=math.ldexp(5.,exponent)
            span=hi-lo
            for cap in (math.nextafter(span,0.),span,math.nextafter(span,math.inf)):
                self.assertEqual(represented_span_within(lo,hi,cap),
                    Fraction.from_float(hi)-Fraction.from_float(lo)<=Fraction.from_float(cap))
        for bad in ((None,1.,1.),(float("nan"),1.,1.),(1.,float("inf"),1.),
                    (2.,1.,1.),(1.,2.,0.),(1.,2.,float("inf"))):
            self.assertFalse(represented_span_within(*bad))


class GenericDensityGridEvidence(unittest.TestCase):
    def test_grid_width_does_not_grant_represented_fusion_or_role(self):
        # Invent a 4-bin toy density under a 0.1 ATR. Its represented
        # endpoints have a wider span; no approximate comparison or tolerance.
        a=.1;q=.25*a
        closes=[.055,.06,.08,.09,.105,.13]+[1.]*14
        frame=pd.DataFrame(index=pd.date_range("2021-01-01",periods=20,tz="UTC"))
        anchors=tuple(range(6))
        z=SimpleNamespace(timeframe="D1",kind="unknown",evidence_types=("density",),
            confirmed_idx=19,created_idx=19,anchor_dates=tuple(frame.index[i] for i in anchors),
            zone_lower=2*q,zone_upper=6*q,zone_id="synthetic-density")
        w=density_grid_width_witness(frame,z,anchors,(closes,closes,closes,[a]*20),
            prefix_sha256="synthetic-prefix",raw_digest="synthetic-raw")
        self.assertIsNotNone(w)
        self.assertTrue(w["grid_width_equals_ATR"])
        self.assertFalse(w["represented_width_at_most_ATR"])
        self.assertFalse(w["formal_role_eligible"])
        self.assertFalse(w["formal_exclusion_verified"])
        self.assertFalse(represented_span_within(z.zone_lower,z.zone_upper,a))
        r={"method":"density","disposition":"VERIFIED_AUXILIARY",
           "basis":"AUDITED_HISTORICAL_DENSITY_BOTH_ROLES","timeframe":"D1",
           "zone_id":"synthetic-density","raw_digest":"synthetic-raw",
           "geometry":(z.zone_lower,z.zone_upper),"density_grid_width_witness":w}
        self.assertTrue(density_grid_representation_discrepancy(r,a))
        self.assertFalse(density_grid_representation_discrepancy({**r,"disposition":"UNKNOWN"},a))
        tamper={**w,"high_bin_exclusive":w["high_bin_exclusive"]+1}
        tamper["proof_sha256"]=_digest({k:v for k,v in tamper.items() if k!="proof_sha256"})
        self.assertFalse(density_grid_representation_discrepancy({**r,"density_grid_width_witness":tamper},a))
        self.assertIsNone(density_grid_width_witness(frame,z,anchors[:-1],
            (closes,closes,closes,[a]*20),prefix_sha256="synthetic",raw_digest="synthetic"))    


class GenericVerifiedQuoteSuffix(unittest.TestCase):
    base=pd.Timestamp("2021-03-01T00:00:00Z")
    source="synthetic-source"
    def times(self,offset):return self.base+pd.Timedelta(minutes=offset)
    def tape(self,quotes):
        rows=tuple((self.times(i).isoformat(),bid,ask) for i,(bid,ask) in enumerate(quotes,1))
        t=VerifiedLiveQuotePath(self.source,self.base,self.times(len(rows)+1),rows,"")
        return replace(t,evidence_sha256=live_quote_path_digest(t.source,t.known_from,t.cutoff,t.rows))
    def call(self,t,direction,*,reference_offset=1,reference_price=None,**kwargs):
        ref=t.rows[reference_offset-1]
        if reference_price is None:reference_price=ref[2 if direction=="long" else 1]
        args=dict(direction=direction,stop=90. if direction=="long" else 110.,
                  target=110. if direction=="long" else 90.,source=self.source,
                  ref_source=self.source,ref_at=self.times(reference_offset),ref_price=reference_price,
                  current_at=pd.Timestamp(t.rows[-1][0]),current_bid=t.rows[-1][1],current_ask=t.rows[-1][2],
                  last_completed=self.base,known_not_before=self.base,cutoff=t.cutoff)
        args.update(kwargs)
        return review_live_quote_path(t,**args)

    def test_mirrored_first_definite_boundary_and_unknown_spread(self):
        clean=(99.,100.)
        for direction,stop,target,partial in (
            ("long",(88.,89.),(111.,112.),(109.,110.)),
            ("short",(111.,112.),(88.,89.),(90.,91.)),
        ):
            with self.subTest(direction=direction):
                self.assertIsNone(self.call(self.tape([clean,clean]),direction))
                for seq,state,reason in (
                    ([stop,target],"INVALID","VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED"),
                    ([target,stop],"COMPLETED","VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED"),
                    ([partial,target],"PATH_UNKNOWN","LIVE_QUOTE_BOUNDARY_SIDE_OR_ORDER_UNKNOWN"),
                ):
                    self.assertEqual(self.call(self.tape([clean,*seq,clean]),direction),
                                     (state,reason,self.times(2)))
                t=self.tape([target,clean])
                self.assertEqual(self.call(t,direction),
                                 ("MISSED","VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED",self.times(1)))

    def test_tamper_stale_causality_wrong_reference_and_endpoints_unknown(self):
        t=self.tape([(99.,100.),(99.,100.)])
        cases=[
            (replace(t,evidence_sha256="tampered"),{}),
            (t,{"source":"wrong-source"}),
            (t,{"reference_price":100.25}),
            (t,{"current_bid":98.5}),
            (t,{"known_not_before":self.times(1)}),
            (t,{"cutoff":self.times(1)}),
            (t,{"last_completed":self.times(1)}),
            (self.tape([(101.,100.),(99.,100.)]),{}),
        ]
        for item,kw in cases:
            with self.subTest(case=kw,rows=item.rows):
                self.assertEqual(self.call(item,"long",**kw)[0],"PATH_UNKNOWN")
        # Rehashed invalid chronology is still invalid.
        bad=replace(t,rows=tuple(reversed(t.rows)))
        bad=replace(bad,evidence_sha256=live_quote_path_digest(bad.source,bad.known_from,bad.cutoff,bad.rows))
        self.assertEqual(self.call(bad,"long")[0],"PATH_UNKNOWN")


if __name__=="__main__":
    unittest.main()
