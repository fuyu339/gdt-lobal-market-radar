"""Four original G math paths, shared raw bid/ask suffix, synthetic only."""
from dataclasses import replace
from unittest import TestCase
import pandas as pd
from src.production.integration.g_adapter import run_g_adapter,prefix_digest,decision_plan_from_g_event
from src.production.integration.automatic_strategy import QuoteArchiveInput,_pa_live_quote_suffix
from src.production.decisions import combine_asset
from test_production_g_adapter import make
from test_production_g import gr_rows,gb_rows,mirror
from test_production_cost_basis import sample


def case(path):
    req=make()
    paths={"G1":(gr_rows(),"support","ask",102.6),"G2":(mirror(gr_rows()),"resistance","bid",97.4),
           "G3":(gb_rows(),"resistance","ask",101.5),"G4":(mirror(gb_rows()),"support","bid",98.5)}
    rows,role,side,reference=paths[path];short=side=="bid"
    b=req.frame.bars.copy();b.loc[:,["open","high","low","close"]]=rows
    zone=replace(req.zone.zone,lower=100 if short else 99.5,upper=100.5 if short else 100,role=role)
    archive=replace(req.zone,zone=zone,prefix_sha256=prefix_digest(b,44))
    obstacle=replace(req.obstacles.obstacles[0],lower=89.6 if short else 110,
        upper=90 if short else 110.4,role="support" if short else "resistance")
    obs=replace(req.obstacles,obstacles=(obstacle,),prefix_sha256=prefix_digest(b,45))
    q=replace(req.quote,side=side,quote=replace(req.quote.quote,quote_source="synthetic G quote",
        reference_price=reference,current_price=reference,
        cost_basis=sample(instrument_id="G11",direction="short" if short else "long",source="fixture verified costs")))
    env={t:"down" if short else "up" for t in ("MN","W1","D1")}
    req=replace(req,frame=replace(req.frame,bars=b),zone=archive,obstacles=obs,quote=q,environment=env,path=path)
    baseline=run_g_adapter(req);assert baseline.eligible is True,baseline.reject_reasons
    return req,baseline.events[path]


def with_tape(req,rows,*,known=None):
    b=req.frame.bars;last=b.index[-1];ref=req.quote.reference_at;cur=req.quote.current_at;cut=req.cutoff
    known=last if known is None else known
    times=[ref]+[ref+pd.Timedelta(minutes=1+n) for n in range(len(rows)-2)]+[cur]
    q=pd.DataFrame(rows,columns=["bid","ask"],index=times)
    archive=QuoteArchiveInput(q,"G11","D1",req.quote.quote.quote_source,"SYNTHETIC",last,cut,cut,True,True)
    tape=_pa_live_quote_suffix(q,archive,known,last,cut)
    return replace(req,quote=replace(req.quote,live_quote_path=tape,live_confirmation_known_at=known,
                                    current_bid=float(q.bid.iloc[-1]),current_ask=float(q.ask.iloc[-1])))


class GVerifiedLiveQuotePathTests(TestCase):
    def test_four_g_paths_actual_derived_boundaries_terminal_and_clean(self):
        for path in ("G1","G2","G3","G4"):
            req,base=case(path);short=req.quote.side=="bid";stop,target=base.stop,base.target
            ref=req.quote.quote.reference_price;clean=(ref,ref+.02) if short else (ref-.02,ref)
            s=(stop+.01,stop+.03) if short else (stop-.03,stop-.01)
            t=(target-.03,target-.01) if short else (target+.01,target+.03)
            partial=(target-.01,target+.01)
            for mids,state,reason in ( ([], "ELIGIBLE",None),([s],"INVALID","VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED"),
                ([t],"COMPLETED","VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED"),
                ([s,t],"INVALID","VERIFIED_LIVE_QUOTE_PROTECTION_TOUCHED"),
                ([t,s],"COMPLETED","VERIFIED_LIVE_QUOTE_FIRST_TARGET_TOUCHED"),
                ([partial,s],"UNKNOWN","LIVE_QUOTE_BOUNDARY_SIDE_OR_ORDER_UNKNOWN")):
                with self.subTest(path=path,state=state,mids=mids):
                    accepted=with_tape(req,[clean,*mids,clean]);r=run_g_adapter(accepted)
                    self.assertEqual(r.status,"COMPLETE",r.reject_reasons);e=r.events[path]
                    self.assertEqual(e.status,state,e.transitions)
                    if state=="ELIGIBLE":
                        self.assertTrue(r.eligible);self.assertEqual(e.rr_net,base.rr_net);self.assertEqual(e.score,base.score)
                        self.assertEqual(r.evidence["live_quote_path_receipt"]["status"],"VERIFIED_NO_BOUNDARY")
                    else:
                        self.assertIsNot(r.eligible,True);self.assertIsNone(e.rr_net)
                        self.assertEqual(e.transitions[-1]["reason"],reason)
                        self.assertEqual(e.transitions[-1]["interpretation"],"TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL")
                        self.assertEqual(e.transitions[-1]["quote_path_sha256"],accepted.quote.live_quote_path.evidence_sha256)
                        self.assertEqual(r.evidence["live_quote_path_receipt"]["status"],state)
                        self.assertIsNone(r.evidence["live_quote_path_receipt"]["actual_order_fill"])
                        self.assertNotIn("history_freshness",e.transitions[-1])
                        if state=="UNKNOWN":self.assertIn("PATH_UNKNOWN",e.flags)
                    p=decision_plan_from_g_event(e,evidence=r.evidence)
                    a={"instrument_id":"G11","symbol":"XAU/USD","snapshot_id":"snapshot","pool":"global","asset_class":"GOLD",
                        "quality_grade":"S","checks_passed":5,"pa_status":"NOT_RUN","g_status":"UNKNOWN"}
                    self.assertEqual(combine_asset(a,[p],allow_synthetic=True)["eligible"] is True,state=="ELIGIBLE")
                    self.assertIsNot(combine_asset(a,[p])["eligible"],True)

    def test_first_quote_already_at_target_missed_and_tamper_unknown(self):
        for path in ("G1","G2","G3","G4"):
            req,base=case(path);short=req.quote.side=="bid";ref=req.quote.quote.reference_price
            clean=(ref,ref+.02) if short else (ref-.02,ref)
            t=(base.target-.03,base.target-.01) if short else (base.target+.01,base.target+.03)
            reference=t[0] if short else t[1]
            missed=replace(req,quote=replace(req.quote,quote=replace(req.quote.quote,reference_price=reference)))
            r=run_g_adapter(with_tape(missed,[t,clean]));self.assertEqual(r.events[path].status,"MISSED")
            self.assertIsNot(r.eligible,True);self.assertIsNone(r.events[path].rr_net)
            okay=with_tape(req,[clean,clean])
            for bad in (replace(okay.quote.live_quote_path,evidence_sha256="wrong"),
                        replace(okay.quote.live_quote_path,source="other")):
                x=run_g_adapter(replace(okay,quote=replace(okay.quote,live_quote_path=bad)))
                self.assertEqual(x.events[path].status,"UNKNOWN");self.assertIn("PATH_UNKNOWN",x.events[path].flags)
                self.assertIsNot(x.eligible,True)

    def test_completed_sixth_bar_precedence_and_open_sixth_has_no_fake_closed_freshness(self):
        for path in ("G1","G2","G3","G4"):
            req,base=case(path);short=req.quote.side=="bid";stop,target=base.stop,base.target
            ref=req.quote.quote.reference_price;clean=(ref,ref+.02) if short else (ref-.02,ref)
            s=(stop+.01,stop+.03) if short else (stop-.03,stop-.01)
            for n,closed_target,expected in ((5,False,"INVALID"),(6,False,"EXPIRED"),(2,True,"COMPLETED")):
                with self.subTest(path=path,n=n,closed_target=closed_target):
                    b=req.frame.bars.copy()
                    for j in range(n):
                        neutral=[102.6+j*.1,103+j*.1,102.4+j*.1,102.8+j*.1]
                        if closed_target and j==n-1:neutral[1]=111.
                        if short:neutral=mirror([neutral])[0]
                        b.loc[b.index[-1]+pd.Timedelta(days=1)]=neutral+[1]
                    last=b.index[-1];cut=last+pd.Timedelta(hours=2);cur=cut-pd.Timedelta(minutes=1)
                    qq=replace(req.quote.quote,current_idx=len(b))
                    q=replace(req.quote,quote=qq,current_at=cur,verified_at=cut,cost_verified_at=cut,cost_valid_through=cut)
                    revised=replace(req,frame=replace(req.frame,bars=b,approved_as_of=cut),quote=q,cutoff=cut)
                    raw=pd.DataFrame([s,clean],columns=["bid","ask"],index=[last+pd.Timedelta(minutes=1),cur])
                    ar=QuoteArchiveInput(raw,"G11","D1",qq.quote_source,"SYNTHETIC",last,cut,cut,True,True)
                    known=b.index[base.confirmation_idx]
                    tape=_pa_live_quote_suffix(raw,ar,known,last,cut)
                    revised=replace(revised,quote=replace(q,live_quote_path=tape,live_confirmation_known_at=known,
                        current_bid=clean[0],current_ask=clean[1]))
                    r=run_g_adapter(revised);self.assertEqual(r.status,"COMPLETE",r.reject_reasons)
                    e=r.events[path];self.assertEqual(e.status,expected,e.transitions)
                    markers=[x for x in e.transitions if "history_freshness" in x]
                    self.assertEqual(len(markers),int(n==6))
                    if n==5:
                        self.assertEqual(e.transitions[-1]["interpretation"],"TECHNICAL_BOUNDARY_OBSERVATION_NOT_FILL")
                        self.assertEqual(decision_plan_from_g_event(e,evidence=r.evidence)["confirmed_age_bars"],5)
                    else:
                        self.assertEqual(r.evidence["live_quote_path_receipt"]["status"],"NOT_RUN_PRIOR_LIFECYCLE_OR_GATE")
