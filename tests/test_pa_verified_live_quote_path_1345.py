"""PA actual source quote suffix technical lifecycle; synthetic fixtures only."""
import unittest
from dataclasses import replace
import pandas as pd
from src.production.integration.automatic_strategy import _pa_live_quote_suffix,QuoteArchiveInput
from src.production.integration.pa_adapter import evaluate_pa_adapter,historical_prefix_digests
from src.production.pa import EntryEvidence,QuoteEvidence
from src.production.decisions import combine_asset
from test_production_pa_adapter import setup


class PALiveQuotePathTests(unittest.TestCase):
    def case(self,d="long"):
        f,a,h,c,i,cut=setup();sig=f["D1"].index[i];when=sig+pd.Timedelta(minutes=1)
        sideprice=100.45
        if d=="short":
            for bars in f.values():
                old=bars.copy()
                bars[["open","high","low","close"]]=200-old[["open","low","high","close"]].to_numpy()
            def mirror_zone(z):
                return replace(z,zone_lower=200-z.zone_upper,zone_upper=200-z.zone_lower,kind="resistance")
            directions={k:"down" for k in c.market_directions}
            target=replace(h.obstacles[0],lower=200-h.obstacles[0].upper,upper=200-h.obstacles[0].lower,kind="support")
            h=replace(h,zone=mirror_zone(h.zone),parent_zone=mirror_zone(h.parent_zone),obstacles=(target,),
                      signal_market_directions=directions,prior_prefix_digests=historical_prefix_digests(f,h.prior_as_of),
                      signal_prefix_digests=historical_prefix_digests(f,h.signal_as_of))
            c=replace(c,market_directions=directions,cost_basis=replace(c.cost_basis,direction="short",entry_side="bid",exit_side="ask"))
            sideprice=99.55
        bid=sideprice-.02 if d=="long" else sideprice
        ask=sideprice if d=="long" else sideprice+.02
        c=replace(c,quote=QuoteEvidence(ask,bid,cut,"synthetic_source",True),
                  path_references={"E1":EntryEvidence(sideprice,when,"synthetic_source",True,True)})
        archive=QuoteArchiveInput(None,"G04","D1","synthetic_source","SYNTHETIC",sig,cut,cut,True,True)
        def run(ctx):
            r=evaluate_pa_adapter(f,a,"synthetic_snapshot",i,d,ctx,h,as_of=cut,synthetic_fixture=True)
            self.assertTrue(r["candidate_evaluated"],r)
            return r,next(x for x in r["result"]["paths"] if x["path_id"]=="E1")
        base,path=run(c)
        self.assertEqual(path["status"],"CURRENT",path)
        self.assertTrue(combine_asset(a,base["plans"],allow_synthetic=True)["eligible"])
        return f,a,h,c,i,cut,when,bid,ask,archive,run,path

    def test_intermediate_two_sided_protect_target_and_unknown_cannot_recover(self):
        for d in ("long","short"):
            f,a,h,c,i,cut,when,bid,ask,archive,run,path=self.case(d)
            sig=f["D1"].index[i];stop,target=path["stop"],path["target"]
            breached_stop=(stop-.03,stop-.01) if d=="long" else (stop+.01,stop+.03)
            breached_target=(target+.01,target+.03) if d=="long" else (target-.03,target-.01)
            partial=(target-.01,target+.01)
            for mids,expected,reason in (
                ([], "CURRENT","VERIFIED_EXECUTION_REFERENCE"),
                ([breached_stop],"INVALID","VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED"),
                ([breached_target],"COMPLETED","VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED"),
                ([breached_stop,breached_target],"INVALID","VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED"),
                ([breached_target,breached_stop],"COMPLETED","VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED"),
                ([partial,breached_stop],"PATH_UNKNOWN","LIVE_QUOTE_BOUNDARY_SIDE_OR_ORDER_UNKNOWN")):
                with self.subTest(direction=d,expected=expected,mids=mids):
                    times=[when]+[sig+pd.Timedelta(minutes=4+n) for n in range(len(mids))]+[cut]
                    q=pd.DataFrame([(bid,ask),*mids,(bid,ask)],columns=["bid","ask"],index=times)
                    tape=_pa_live_quote_suffix(q,archive,sig,sig,cut)
                    out,p=run(replace(c,live_quote_path=tape))
                    self.assertEqual(p["status"],expected,p)
                    self.assertEqual(p["reason"],reason)
                    if expected!="CURRENT":
                        self.assertIsNot(combine_asset(a,out["plans"],allow_synthetic=True)["eligible"],True)
                        self.assertEqual(p["life"][-1]["interpretation"],"TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL")
                        self.assertEqual(p["life"][-1]["quote_path_sha256"],tape.evidence_sha256)
                        self.assertIsNone(p["rr_net"])

    def test_limit_waiting_path_first_target_before_own_reference_is_missed(self):
        for d in ("long","short"):
            f,a,h,c,i,cut,when,_,_,archive,run,_=self.case(d)
            sig=f["D1"].index[i]
            # Use the EXISTING test_12_target_before_retrace_missed
            # synthetic barrier (103.7–104, mirrored short), rather than
            # the baseline E1-only obstacle outside the E5 4ATR range.
            obstacle=replace(h.obstacles[0],lower=103.7 if d=="long" else 96.,
                             upper=104. if d=="long" else 96.3)
            h=replace(h,obstacles=(obstacle,))
            def run_limit(ctx):
                out=evaluate_pa_adapter(f,a,"synthetic_snapshot",i,d,ctx,h,as_of=cut,synthetic_fixture=True)
                self.assertTrue(out["candidate_evaluated"],out)
                return out,next(p for p in out["result"]["paths"] if p["path_id"]=="E5")
            out,geometry=run_limit(c)
            entry=geometry["intended_entry"];target=geometry["target"]
            side=entry-.01 if d=="long" else entry+.01
            bid=side-.02 if d=="long" else side
            ask=side if d=="long" else side+.02
            reference_at=sig+pd.Timedelta(minutes=5)
            ref=EntryEvidence(side,reference_at,"synthetic_source",True,True)
            c=replace(c,path_references={"E5":ref},quote=QuoteEvidence(ask,bid,cut,"synthetic_source",True))
            endpoint_only,path=run_limit(c)
            self.assertEqual(path["status"],"CURRENT",path)
            first_target=(target+.01,target+.03) if d=="long" else (target-.03,target-.01)
            q=pd.DataFrame([first_target,(bid,ask),(bid,ask)],columns=["bid","ask"],index=[when,reference_at,cut])
            tape=_pa_live_quote_suffix(q,archive,sig,sig,cut)
            result,p=run_limit(replace(c,live_quote_path=tape))
            self.assertEqual(p["status"],"MISSED",p)
            self.assertEqual(p["reason"],"VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED")
            self.assertIsNot(combine_asset(a,result["plans"],allow_synthetic=True)["eligible"],True)

    def test_wrong_tape_hash_or_reference_endpoint_cannot_grant_current(self):
        f,a,h,c,i,cut,when,bid,ask,archive,run,path=self.case()
        sig=f["D1"].index[i]
        q=pd.DataFrame([(bid,ask),(bid,ask)],columns=["bid","ask"],index=[when,cut])
        tape=_pa_live_quote_suffix(q,archive,sig,sig,cut)
        for bad in (replace(tape,evidence_sha256="forged"),replace(tape,source="other")):
            out,p=run(replace(c,live_quote_path=bad));self.assertEqual(p["status"],"PATH_UNKNOWN")
            self.assertIsNot(combine_asset(a,out["plans"],allow_synthetic=True)["eligible"],True)
        q.iloc[0,q.columns.get_loc("ask")]=ask+.01
        other=_pa_live_quote_suffix(q,archive,sig,sig,cut)
        out,p=run(replace(c,live_quote_path=other))
        self.assertEqual(p["reason"],"LIVE_QUOTE_PATH_REFERENCE_ENDPOINT_MISSING")

if __name__=="__main__":unittest.main()
