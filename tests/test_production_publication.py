"""All permission/source/price examples synthetic; no live license grant."""
import json,tempfile,unittest,hashlib
from pathlib import Path
from dataclasses import replace,asdict
from unittest.mock import patch
from src.production.publication import (Purpose,State,ScopeGrant,SnapshotEvidence,UniverseAsset,
    PublicDerivedResult,PublicExport,authorize,build_public_export,build_redacted_public_export,
    archive_public_export,production_universe,_hash)
from src.production.publication.__main__ import verify_release_bundle

NOW="2026-12-22T10:00:00+00:00"
LATER="2026-12-24T10:00:00+00:00"
ASSET=UniverseAsset("G04","EUR/USD","Synthetic EUR/USD","global")

def snapshot(**changes):
    return replace(SnapshotEvidence("synthetic-snapshot","synthetic-source","synthetic-dataset","G04","market-spot",
          "2026-12-21T21:00:00+00:00","2026-12-21T22:00:00+00:00",True,True,False),**changes)

def grant(purpose=Purpose.PUBLIC_DERIVED_REPORT,state=State.ALLOWED,**changes):
    return replace(ScopeGrant("synthetic-source","synthetic-dataset",purpose,state,
            "synthetic-proof","terms-v1","https://example.com/legal",
            "2026-12-21T00:00:00+00:00","2026-12-20T00:00:00+00:00","2026-12-23T23:59:00+00:00",
            True,"Example Source","https://example.com/attribution"),**changes)

def market(**changes):
    return replace(PublicDerivedResult("G04","MARKET_SUMMARY",("synthetic-snapshot",),NOW,"calculation-v1",
              "PUBLIC_APPROVED_INPUTS",True,True,"A",(True,)*5,
              {"D1_structure":"UP","attention":80,"pa_status":"ELIGIBLE","g_status":"UNKNOWN",
               "pa_score":90,"rr_net":2.5,"formal_status":"ELIGIBLE","formal_eligibility":True}),**changes)

def build(candidate=market(),rights=(grant(),),snapshots=(snapshot(),)):
    return build_public_export((ASSET,),(candidate,),rights,snapshots,as_of=NOW)

class PublicationTests(unittest.TestCase):
    def test_four_independent_scopes_mixed_permissions(self):
        grants=(grant(Purpose.HISTORICAL_RESEARCH),grant(Purpose.PRIVATE_AUTOMATED_CURRENT,State.DENIED),
                grant(Purpose.PUBLIC_DERIVED_REPORT,State.UNKNOWN),grant(Purpose.RAW_REDISTRIBUTION,State.DENIED))
        self.assertIs(authorize(grants,snapshot(),Purpose.HISTORICAL_RESEARCH,as_of=NOW).state,State.ALLOWED)
        self.assertIs(authorize(grants,snapshot(),Purpose.PRIVATE_AUTOMATED_CURRENT,as_of=NOW).state,State.DENIED)
        self.assertIs(authorize(grants,snapshot(),Purpose.PUBLIC_DERIVED_REPORT,as_of=NOW).state,State.UNKNOWN)
        self.assertIs(authorize(grants,snapshot(),Purpose.RAW_REDISTRIBUTION,as_of=NOW).state,State.DENIED)
        self.assertEqual(build(rights=grants).payload["market_computed_count"],0)

    def test_historical_yes_does_not_authorize_private_current_or_public(self):
        rights=[grant(Purpose.HISTORICAL_RESEARCH)]
        for scope in (Purpose.PRIVATE_AUTOMATED_CURRENT,Purpose.PUBLIC_DERIVED_REPORT,Purpose.RAW_REDISTRIBUTION):
            self.assertEqual(authorize(rights,snapshot(),scope,as_of=NOW).reason,"EXACT_PURPOSE_PERMISSION_MISSING")
        self.assertEqual(build(rights=rights).payload["asset_rows"][0]["market"]["status"],"UNKNOWN")

    def test_public_derived_yes_does_not_authorize_raw(self):
        rights=[grant()]
        self.assertIs(authorize(rights,snapshot(),Purpose.RAW_REDISTRIBUTION,as_of=NOW).state,State.UNKNOWN)
        p=build(rights=rights).payload
        self.assertEqual(p["market_computed_count"],1)
        self.assertEqual(p["asset_rows"][0]["market"]["values"]["attention"],80)
        self.assertEqual(p["board_status"],"NOT_RUN_PUBLIC_RANKING_RECOMPUTATION_REQUIRED")
        self.assertTrue(all(not x for x in p["boards"].values()))

    def test_private_price_sentinel_never_leaks_even_public_grant(self):
        secret=987654321.123456
        private=market(values={"close":secret,"open":secret,"raw_ohlc":[secret],"notes":"PRIVATE_SENTINEL_PATH"})
        for rights in ((grant(),),(grant(Purpose.PRIVATE_AUTOMATED_CURRENT),),(grant(state=State.DENIED),)):
            p=build(candidate=private,rights=rights).payload
            self.assertEqual(p["asset_rows"][0]["market"]["status"],"UNKNOWN")
            text=json.dumps(p)
            self.assertNotIn("987654321",text);self.assertNotIn("PRIVATE_SENTINEL_PATH",text)
        self.assertEqual(build(candidate=market(input_scope="PRIVATE_AUTOMATED_CURRENT")).payload["market_computed_count"],0)

    def test_mixed_sources_and_snapshots_redacted(self):
        second=snapshot(snapshot_id="s2",source_id="other-source",definition_id="different-cutoff")
        p=build(market(source_snapshot_ids=("synthetic-snapshot","s2")),snapshots=(snapshot(),second)).payload
        self.assertEqual(p["asset_rows"][0]["market"]["reason"],"MIXED_OR_MISSING_SOURCE_SNAPSHOTS")
        # A public right for source A doesn't implicitly grant source B.
        self.assertEqual(build(market(source_snapshot_ids=("s2",)),snapshots=(second,)).payload["market_computed_count"],0)
        with self.assertRaisesRegex(ValueError,"AMBIGUOUS_SNAPSHOT"):
            build(snapshots=(snapshot(),snapshot()))

    def test_stale_future_wrong_dataset_and_conflicting_grants(self):
        self.assertIs(authorize([grant()],snapshot(),Purpose.PUBLIC_DERIVED_REPORT,as_of=LATER).state,State.UNKNOWN)
        for g in (grant(valid_until=None),grant(verified_at=LATER),grant(dataset_id="different"),
                  grant(effective_from="2026-12-22T00:00:00+00:00"),grant(obligations_satisfied=None)):
            self.assertIsNot(authorize([g],snapshot(),Purpose.PUBLIC_DERIVED_REPORT,as_of=NOW).state,State.ALLOWED)
        self.assertIs(authorize([grant(),grant(state=State.DENIED,evidence_id="conflict")],snapshot(),Purpose.PUBLIC_DERIVED_REPORT,as_of=NOW).state,State.UNKNOWN)

    def test_snapshot_provenance_quality_and_future_checks(self):
        for s in (snapshot(binding_verified=False),snapshot(retrieved_at=LATER),snapshot(production_data_approved=False),snapshot(instrument_id="G08")):
            self.assertEqual(build(snapshots=(s,)).payload["market_computed_count"],0)
        for c in (market(dependencies_complete=False),market(derivation_verified=None),market(necessary_checks=(True,)*4+(False,)),market(computed_as_of=LATER)):
            self.assertEqual(build(candidate=c).payload["market_computed_count"],0)

    def test_reference_approved_ancillary_never_market_ohlc_or_rank(self):
        ref_snap=snapshot(production_data_approved=False,reference_data_approved=True,definition_id="daily-reference")
        ref=market(kind="REFERENCE_SUMMARY",quality_grade=None,necessary_checks=(),
                   values={"reference_type":"DAILY_REFERENCE","reference_date":"2026-12-21","change_1_pct":.2})
        p=build(candidate=ref,snapshots=(ref_snap,)).payload
        self.assertEqual(p["reference_computed_count"],1)
        self.assertEqual(p["market_computed_count"],0)
        self.assertEqual(p["asset_rows"][0]["market"]["status"],"UNKNOWN")
        self.assertTrue(all(not x for x in p["boards"].values()))
        self.assertEqual(build(candidate=replace(ref,values={**ref.values,"reference_date":"2026-12-25"}),snapshots=(ref_snap,)).payload["reference_computed_count"],0)

    def test_universe_redacted_shell_61_plus_8(self):
        p=build_redacted_public_export(as_of=NOW).payload
        self.assertEqual(sum(x["pool"]!="reserve" for x in p["asset_rows"]),61)
        self.assertEqual(sum(x["pool"]=="reserve" for x in p["asset_rows"]),8)
        self.assertEqual(p["market_computed_count"],0)
        self.assertTrue(all(x["market"]["status"]=="UNKNOWN" for x in p["asset_rows"]))

    def test_archive_expired_grant_preserves_old_pointer_and_report(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            product=build()
            ptr=archive_public_export(product,root,[grant()],[snapshot()],publication_as_of=NOW)
            pointer_before=(root/"latest.json").read_bytes()
            old=(root/ptr["relative_report"]).read_bytes()
            with self.assertRaisesRegex(ValueError,"REVALIDATION_FAILED"):
                archive_public_export(product,root,[grant()],[snapshot()],publication_as_of=LATER)
            self.assertEqual((root/"latest.json").read_bytes(),pointer_before)
            self.assertEqual((root/ptr["relative_report"]).read_bytes(),old)
            with patch("src.production.publication.os.replace",side_effect=OSError("synthetic failed pointer promotion")):
                with self.assertRaises(OSError):
                    archive_public_export(product,root,[grant()],[snapshot()],publication_as_of="2026-12-22T11:00:00+00:00")
            self.assertEqual((root/"latest.json").read_bytes(),pointer_before)
            self.assertEqual((root/ptr["relative_report"]).read_bytes(),old)

    def test_tampered_export_rejected_no_write(self):
        product=build();product.payload["asset_rows"][0]["market"]["values"]["close"]=123456789
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaisesRegex(ValueError,"HASH_MISMATCH"):
                archive_public_export(product,root,[grant()],[snapshot()],publication_as_of=NOW)
            self.assertEqual(list(root.iterdir()),[])
            forged=PublicExport(product.payload,_hash(product.payload))
            with self.assertRaisesRegex(ValueError,"UNSUPPORTED_OR_RAW_FIELD"):
                archive_public_export(forged,root,[grant()],[snapshot()],publication_as_of=NOW)

    def test_guard_release_binding_and_clean_output_no_private_files(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);export=build()
            pointer=archive_public_export(export,root/"versions",[grant()],[snapshot()],publication_as_of=NOW)
            bundle=root/"versions"/pointer["run_id"]
            out=root/"clean"
            with self.assertRaisesRegex(ValueError,"REQUIRED_RELEASE_FILE"):
                verify_release_bundle(bundle,publication_as_of=NOW,output=out)
            e={"schema_version":"v4.2-public-release-evidence-1","release_approved":True,
               "approval_reference":"synthetic-only-test","content_sha256":export.content_sha256,
               "grants":[asdict(grant())],"snapshots":[asdict(snapshot())]}
            (bundle/"release_evidence.json").write_text(json.dumps(e))
            (bundle/"private.sqlite").write_text("PRIVATE_PRICE_SENTINEL")
            r=verify_release_bundle(bundle,publication_as_of=NOW,output=out)
            self.assertTrue(r["staged"])
            self.assertEqual({x.name for x in out.iterdir()},{"index.html","report.json"})
            self.assertNotIn("PRIVATE_PRICE_SENTINEL",(out/"index.html").read_text())
            (bundle/"index.html").write_text("PRIVATE_HTML_SENTINEL")
            with self.assertRaisesRegex(ValueError,"PUBLIC_HTML_DIFFERS"):
                verify_release_bundle(bundle,publication_as_of=NOW,output=root/"blocked")
            self.assertFalse((root/"blocked").exists())

if __name__=="__main__":unittest.main()
