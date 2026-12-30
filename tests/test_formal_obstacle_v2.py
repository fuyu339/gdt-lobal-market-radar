import unittest
from dataclasses import replace,asdict
from src.production.structure.formal_obstacle_v2 import (
    METHODS,PERIODS,Root,Member,Fusion,MethodEvidence,DynamicProjection,Universe,Exclusion,Path,
    digest,verify,evaluate_path,calculate_reference_net)
T="2026-01-05T00:00:00Z"; OLD="2025-12-31T00:00:00Z"
H="a"*64

def fixture():
    root=Root("snapshot","SYNTHETIC_V2","D1",T,T,T,T,"registry",H,
              tuple((p,H)for p in PERIODS),tuple((p,H)for p in PERIODS),H)
    anchors=((1,"2025-12-29T00:00:00Z",106.0),(2,OLD,107.0))
    model=DynamicProjection(anchors,1.0,105.0,105.0,3,T,(108.,108.),
                            digest([anchors,1.0,105.0,105.0,1]),1,T)
    members=(
        Member("base",1,"horizontal","D1","support",True,OLD,OLD,OLD,(98.,99.),H,("r1",),4.),
        Member("trend",1,"trendline","D1","resistance",True,OLD,OLD,OLD,(108.,108.),H,("r2",),None,dynamic=model),
        Member("density",1,"density","W1","resistance",True,OLD,OLD,OLD,(110.,111.),H,("r3",),None),
        Member("far",1,"horizontal","D1","resistance",True,OLD,OLD,OLD,(114.,115.),H,("r4",),4.),
        Member("fib",1,"fibonacci","D1","resistance",True,OLD,OLD,OLD,(113.,114.),H,("r5",),None))
    fusion=Fusion("fused",("far","fib"),(113.,115.),"resistance",
                  digest([asdict(members[3]),asdict(members[4])]),H,("r4","r5"),4.)
    ex=Exclusion("expired","H4","gap","INDEPENDENT_FILLED_GAP",H)
    out=Universe(root,(),members,(ex,),(fusion,))
    return rows(out)

def rows(u):
    method=[]
    for period in PERIODS:
        for m in METHODS:
            mi=tuple(sorted(x.stable_id for x in u.members if (x.period,x.method)==(period,m)))
            ei=tuple(sorted(x.raw_id for x in u.exclusions if (x.period,x.method)==(period,m)))
            objs=[asdict(next(x for x in u.members if x.stable_id==i))for i in mi]+[asdict(next(x for x in u.exclusions if x.raw_id==i))for i in ei]
            raw=tuple(sorted(mi+ei))
            method.append(MethodEvidence(period,m,digest(list(raw)),digest(objs),H,"COMPLETE_VERIFIED_SET" if raw else "AUDITED_EMPTY",raw,mi,ei))
    return replace(u,methods=tuple(method))

def path(u,strategy="PA",direction="long"):
    return Path("p-"+strategy,u.proof_digest,strategy,direction,"base" if direction=="long"else"fused",T,3,100. if direction=="long"else 112.,97. if direction=="long"else 115.,5.,.25,H)

class TestFormalObstacleV2(unittest.TestCase):
    def test_shared_directional_path_with_dynamic_nearest(self):
        u=fixture();self.assertTrue(verify(u)[0])
        for s in ("PA","G1","G2","G3","G4","G5","G6"):
            a=evaluate_path(u,path(u,s))
            self.assertEqual(a["obstacle_id"],"trend")
            self.assertEqual(a["target"],107.75)
            self.assertAlmostEqual(a["gross_RR"],7.75/3)
            self.assertIsNone(a["formal_net_RR"])
            self.assertAlmostEqual(calculate_reference_net(a,cost_win=.25,cost_loss=.25,entry=100.,stop=97.,direction="long"),7.5/3.25)
        a=evaluate_path(u,path(u,"PA","short"));self.assertEqual(a["obstacle_id"],"base")
        self.assertEqual(a["target"],99.25)
    def test_frozen_search_origin_is_not_executable_quote(self):
        u=fixture()
        for strategy,kind,pid in (("PA","FROZEN_SIGNAL_CLOSE","E1"),("PA","FROZEN_PLANNED_ENTRY","E2"),("G1","FROZEN_SIGNAL_CLOSE","p-G1")):
            p=replace(path(u,strategy),path_id=pid,entry=109.,search_origin=100.,search_origin_kind=kind)
            r=evaluate_path(u,p)
            self.assertEqual(r["obstacle_id"],"trend")
            self.assertEqual(r["target"],107.75)
            self.assertIsNone(r["gross_RR"])
            self.assertIsNone(calculate_reference_net(r,cost_win=.25,cost_loss=.25,entry=100.,stop=97.,direction="long"))
            self.assertIsNone(r["formal_net_RR"])
            self.assertFalse(r["source_authority_verified"])
            self.assertEqual(evaluate_path(u,replace(p,search_origin_kind="WRONG"))["reason"],"PATH_ANCHOR_KIND_INVALID")
    def test_channel_uses_original_base_and_opposite_edge(self):
        u=fixture()
        a=((1,"2025-12-27T00:00:00Z",100.),(2,"2025-12-28T00:00:00Z",101.),
           (3,"2025-12-29T00:00:00Z",102.1),(4,"2025-12-30T00:00:00Z",108.),(5,OLD,109.))
        r={"method":"channel","slope_per_period":1.,"parallel_offset":5.,
           "anchor_time_price_confirmations":tuple(("support" if i<3 else "resistance",idx,t,v,t)for i,(idx,t,v) in enumerate(a)),
           "actual_publication_verified":False,"formal_role_or_version_verified":False}
        r["recognition_sha256"]=digest(r)
        d=DynamicProjection(a,1.,104.,104.,6,T,(110.,110.),digest([a,1.,104.,104.,1,r["recognition_sha256"]]),1,T,r)
        self.assertTrue(d.valid(u.root,(110.,110.),"channel"))
        self.assertFalse(replace(d,recognition={**r,"parallel_offset":7.}).valid(u.root,(110.,110.),"channel"))
        self.assertFalse(replace(d,intercept_lower=105.).valid(u.root,(110.,110.),"channel"))
    def test_missing_and_duplicate_inventory(self):
        u=fixture()
        for v in (replace(u,methods=u.methods[:-1]),replace(u,methods=u.methods[:-1]+u.methods[:1]),replace(u,exclusions=())):
            self.assertFalse(verify(v)[0])
            self.assertIsNone(evaluate_path(v,path(v))["target"])
    def test_unknown_role_and_raw_exclusion(self):
        u=fixture()
        for v in (rows(replace(u,members=(replace(u.members[0],role="unknown"),)+u.members[1:])),
                  rows(replace(u,exclusions=(replace(u.exclusions[0],proof_digest=""),)))):
            self.assertFalse(verify(v)[0])
    def test_dynamic_and_future_clock(self):
        u=fixture();m=u.members[1]
        for d in (replace(m.dynamic,slope=2.),replace(m.dynamic,projected_at=OLD),replace(m.dynamic,expiry_at=OLD)):
            v=rows(replace(u,members=(u.members[0],replace(m,dynamic=d))+u.members[2:]))
            self.assertFalse(verify(v)[0])
        self.assertFalse(verify(replace(u,root=replace(u.root,decision_at=OLD)))[0])
    def test_adjunct_fusion_and_independent_reaction(self):
        u=fixture()
        for v in (replace(u,fusions=()),replace(u,fusions=(replace(u.fusions[0],ledger=("r4","r4")),)),
                 rows(replace(u,members=(replace(u.members[0],reaction_ids=("r2",)),)+u.members[1:]))):
            self.assertFalse(verify(v)[0])
    def test_wrong_scope_and_actual_review_never_promote(self):
        u=fixture();p=path(u)
        actual=replace(u,root=replace(u.root,lane="ACTUAL_REVIEW_ONLY"))
        self.assertIsNone(evaluate_path(actual,p)["target"])
        r=evaluate_path(actual,path(actual))
        self.assertIsNone(r["formal_net_RR"]);self.assertIsNone(r["formal_trade_eligible"])
        self.assertIsNone(evaluate_path(u,replace(p,projection_at=OLD))["target"])

if __name__=="__main__":unittest.main()

class TestV2Join(unittest.TestCase):
    def test_exact_join_and_cross_path_refusal(self):
        from tests.test_production_obstacle_search_binding import plans,short_plans
        from src.production.structure.formal_obstacle_v2 import join_bound_synthetic_plan
        for plan in (*plans(),*short_plans()):
            b=plan['execution_binding']['first_obstacle'];signal=str(plan['signal_time']);d=plan['direction']
            strategy='PA' if plan['method']=='PA' else plan['path_id']
            root=Root(plan['snapshot_id'],plan['instrument_id'],plan['timeframe'],signal,signal,signal,signal,'registry',H,
                      tuple((t,H)for t in PERIODS),tuple((t,H)for t in PERIODS),H)
            known=str(b.get('confirmed_at',signal));created=str(b.get('created_at',known))
            origin=Member(plan['zone_id'],plan['zone_version'],'horizontal',plan['timeframe'],'support' if d=='long' else 'resistance',True,
                          signal,signal,signal,(plan['zone_lower'],plan['zone_upper']),H,('origin',),plan['zone_stars'])
            target=Member(b['obstacle_id'],1,b['kind'],plan['timeframe'],b['role'],True,created,known,known,
                          (b['lower'],b['upper']),H,('target',),b['stars'])
            u=rows(Universe(root,(),(origin,target),(),()))
            p=Path(plan['path_id'],u.proof_digest,strategy,d,plan['zone_id'],signal,b.get('signal_idx',0),plan['entry'],plan['stop'],
                   b['atr20_before_signal'],b['target_buffer'],digest([plan['event_id'],plan['path_id'],plan['zone_id'],d,plan['stop']]),
                   b['search_origin'],b['search_origin_kind'],plan['event_id'])
            r=join_bound_synthetic_plan(u,p,plan)
            self.assertEqual(r['synthetic_classification'],'QUALIFIED',r['reason'])
            self.assertIsNone(r['formal_net_RR'])
            self.assertFalse(r['source_authority_verified'])
            self.assertEqual(r['universe_digest'],u.proof_digest)
            self.assertEqual(join_bound_synthetic_plan(u,replace(p,search_origin=p.entry),plan)['synthetic_classification'],'UNKNOWN')
            self.assertEqual(join_bound_synthetic_plan(u,replace(p,event_id='another'),plan)['synthetic_classification'],'UNKNOWN')
            self.assertIsNone(calculate_reference_net(evaluate_path(u,p),cost_win=.01,cost_loss=.01,entry=p.entry+.01,stop=p.stop,direction=d))
            actual=replace(u,root=replace(u.root,lane="ACTUAL_REVIEW_ONLY"))
            self.assertEqual(join_bound_synthetic_plan(actual,replace(p,universe_digest=actual.proof_digest),plan)['reason'],'V2_ACTUAL_REGISTRY_AUTHORITY_NOT_ESTABLISHED')
