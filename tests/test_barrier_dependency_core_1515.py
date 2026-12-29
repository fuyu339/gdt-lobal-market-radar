"""Synthetic dependency graph tests isolated from source/strategy authority."""
import unittest
from src.production.structure.barrier_dependency_core import (
    _barrier_dependency_paths, _minimum_barrier_ledger,
    _direct_pairwise_rating_dependency,
    _density_neutral_barrier_receipt,
    _impulse_independent_role_or_exclusion_verified,
)


def graph():
    spec={
        "parent":("MN",(100.,101.)),
        "peer":("W1",(100.5,101.5)),
        "unrelated_upper":("MN",(101.2,101.8)),
        "child":("D1",(100.9,101.1)),
        "other_child":("H4",(101.3,101.4)),
        "child_bridge":("D1",(101.05,101.2)),
    }
    nodes={k:{"timeframe":tf,"role":"resistance","bounds":bounds,
               "members":((tf,k),)} for k,(tf,bounds) in spec.items()}
    adj={k:() for k in nodes}
    adj.update(parent=("peer",),peer=("parent","unrelated_upper"),
               unrelated_upper=("peer",),child=("child_bridge",),
               child_bridge=("child",))
    return {"nodes":nodes,"adjacency":adj,
        "component_by_member_role":{((tf,k),"resistance"):k for k,(tf,_) in spec.items()},
        "exclusions":{},"member_proofs":{}}


def raw(g,kind="horizontal"):
    return {(x["timeframe"],kind,z):{"geometry":x["bounds"],
        "disposition":"UNKNOWN","current_role":None} for z,x in g["nodes"].items()}


class BarrierDependencyCoreTests(unittest.TestCase):
    def test_higher_targets_never_feed_back_from_lower_children(self):
        g=graph();paths,edges=_barrier_dependency_paths(g,"resistance",100.1,100.2)
        self.assertEqual(set(paths),{"parent","peer","unrelated_upper"})
        self.assertIn(("child","parent","POSSIBLE_PARENT_OVERLAP"),edges)
        self.assertNotIn(("parent","child","POSSIBLE_PARENT_OVERLAP"),edges)
        out,_=_minimum_barrier_ledger(raw(g),{},g,needed="resistance",
            scope_lo=100.1,scope_hi=100.2,qualified_raw={},qualified_fused={},graph_complete=True)
        states={r["key"][2]:r["state"] for r in out}
        self.assertEqual(states["parent"],"D")
        self.assertEqual(states["child"],"C")
        self.assertEqual(states["other_child"],"C")

    def test_lower_scope_retains_its_higher_parent_and_same_period_fusion(self):
        g=graph();paths,edges=_barrier_dependency_paths(g,"resistance",101.07,101.08)
        self.assertTrue({"child","child_bridge","parent","peer","unrelated_upper"}<=set(paths))
        self.assertNotIn("other_child",paths)
        self.assertIn(("child","child_bridge","POSSIBLE_OVERWIDTH_FUSION_INFLUENCE"),edges)

    def test_pairwise_local_rating_does_not_consume_recursively_upgraded_peer(self):
        g=graph();rating,reached=_direct_pairwise_rating_dependency(
            g["nodes"],g["adjacency"],{"parent","child"})
        self.assertEqual(rating,{"parent"})
        self.assertEqual(reached,{"parent","peer","child"})
        # The other MN node becomes relevant only if it is independently
        # a possible selected or competing parent seed.
        rating,reached=_direct_pairwise_rating_dependency(
            g["nodes"],g["adjacency"],{"parent","unrelated_upper","child"})
        self.assertEqual(rating,{"parent","unrelated_upper"})
        self.assertEqual(reached,{"parent","peer","unrelated_upper","child"})

    def test_incomplete_graph_never_grants_disconnected_C(self):
        g=graph()
        out,_=_minimum_barrier_ledger(raw(g),{},g,needed="resistance",
            scope_lo=100.1,scope_hi=100.2,qualified_raw={},qualified_fused={},graph_complete=False)
        self.assertEqual({r["state"] for r in out},{"D"})

    def test_impulse_assertion_never_resolves_formal_role_or_exclusion(self):
        g=graph();r=raw(g,"impulse_origin")
        key=("MN","impulse_origin","parent")
        r[key].update(disposition="VERIFIED_AUXILIARY",current_role="resistance",
                      synthetic_role_proof=True,completion_hash="a"*64)
        self.assertFalse(_impulse_independent_role_or_exclusion_verified(r[key]))
        out,_=_minimum_barrier_ledger(r,{},g,needed="resistance",scope_lo=100.1,scope_hi=100.2,
            qualified_raw={key:{"pretended":"proof"}},qualified_fused={},graph_complete=True)
        self.assertEqual(next(x for x in out if x["key"]==key)["state"],"D")

    def test_neutral_density_predicate_does_not_authorize_directional_fusion(self):
        g=graph();r=raw(g,"density");key=("MN","density","parent")
        r[key].update(current_role="both",original_role="unknown",disposition="VERIFIED_AUXILIARY",
                      basis="AUDITED_HISTORICAL_DENSITY_BOTH_ROLES")
        self.assertTrue(_density_neutral_barrier_receipt(r[key],"both"))
        self.assertFalse(_density_neutral_barrier_receipt(r[key],"resistance"))
        f={"fused":{"timeframe":"MN","kind":"resistance","bounds":g["nodes"]["parent"]["bounds"],
                     "constituents":("parent",),"all_actual_members_verified":True}}
        out,_=_minimum_barrier_ledger(r,f,g,needed="resistance",scope_lo=100.1,scope_hi=100.2,
            qualified_raw={key:{"standalone_method":"density"}},qualified_fused={"fused":{}},graph_complete=True)
        states={x["key"]:x["state"] for x in out}
        self.assertEqual(states[key],"A")
        self.assertEqual(states[("MN","fused","fused")],"D")
