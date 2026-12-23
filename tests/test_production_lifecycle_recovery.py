"""Explicit historical-asof replay evidence fixtures are synthetic only."""
from datetime import datetime,timedelta,timezone
from copy import deepcopy
from pathlib import Path
import tempfile
import json
import unittest
from src.production.lifecycle import make_event
from src.production.lifecycle.recovery import SCHEMA,replay_initial_30,persist_replay_receipt,load_replay_evidence,frozen_birth_binding,recover_existing_event

STAMP=lambda i:(datetime(2026,1,1,tzinfo=timezone.utc)+timedelta(days=i)).isoformat()
DIGEST="a"*64

def envelope(with_event=False):
    timestamps=[STAMP(i) for i in range(1,31)]
    steps=[]
    for i,t in enumerate(timestamps,1):
        step={"instrument_id":"SYNTHETIC","timeframe":"D1","as_of":t,"rules_hash":"rules",
              "snapshot_id":f"verified-prefix-{i}","source_signature":"unchanged",
              "data_approved":True,"continuity_verified":True,"prefix_only":True,"latest_at_that_asof_verified":True,
              "data_evidence_id":f"data-id-{i}","prefix_sha256":DIGEST,
              "bar":{"bar_end":t,"is_closed":True,"open":100,"high":101,"low":99,"close":100},
              "strategy_evaluations":{m:{"status":"COMPLETED","outcome":"NO_SIGNAL","as_of":t,
                  "snapshot_id":f"verified-prefix-{i}","evidence_id":f"{m}-{i}","all_events_enumerated":True,"expected_birth_event_ids":[]}
                    for m in ("PA","G")},
              "births":[],"active_event_transitions":[]}
        steps.append(step)
    e={"schema_version":SCHEMA,"instrument_id":"SYNTHETIC","timeframe":"D1","cutoff":timestamps[-1],
       "rules_hash":"rules","archival_allowed":True,
       "calendar_evidence":{"verified":True,"calendar_id":"fixture-verified-calendar","source_id":"fixture source",
                            "as_of":timestamps[-1],"expected_bar_ends":timestamps,"latest_expected_complete_verified":True},
       "warmup_evidence":{"data_approved":True,"sufficient_for_strategy":True,"continuity_verified":True,"prefix_only":True,
                          "first_bar_end":"2025-01-01T00:00:00Z","last_bar_end":STAMP(0),"as_of":STAMP(0),
                          "snapshot_id":"warm-up","evidence_id":"warmup-receipt","prefix_sha256":DIGEST,"source_signature":"unchanged"},"steps":steps}
    if with_event:
        first=steps[0];first["strategy_evaluations"]["PA"]["outcome"]="SIGNAL"
        event=make_event(instrument="SYNTHETIC",timeframe="D1",zone_id="Z",strategy="PA",direction="long",
                         signal_time=STAMP(1),frozen={"stop":90,"target":120,"entry":110,"entry_style":"breakout"},
                         ttl=4,status="WAIT_ENTRY")
        first["births"]=[{"event":event,"frozen_evidence_verified":True,"zone_confirmed_at":STAMP(0),
             "zone_frozen_at":STAMP(0),"target_evidence_as_of":STAMP(1),"event_snapshot_as_of":STAMP(1),
             "frozen_snapshot_id":"historical-zone-snapshot","frozen_evidence_id":"verified-frozen-zone",
             "frozen_snapshot_as_of":STAMP(0),"frozen_prefix_sha256":DIGEST,"frozen_data_snapshot_id":"warm-up","frozen_data_evidence_id":"warmup-receipt","strategy_evidence_id":"PA-1"}]
        first["strategy_evaluations"]["PA"]["expected_birth_event_ids"]=[event["event_id"]]
        first["births"][0]["frozen_birth_binding_sha256"]=frozen_birth_binding(first["births"][0],first)
        for step in steps[1:5]:
            step["active_event_transitions"]=[{"event_id":event["event_id"],"version":1,"verified":True,
                 "as_of":step["as_of"],"snapshot_id":step["snapshot_id"],"evidence_id":"transition-"+step["as_of"],
                 "frozen_birth_binding_sha256":first["births"][0]["frozen_birth_binding_sha256"],
                 "verified_flags":{"entry_touch":False,"invalidated":False}}]
    return e

class ReplayRecoveryTests(unittest.TestCase):
    def test_signal_without_birth_and_missing_inventory_fail_closed(self):
        e=envelope();e["steps"][0]["strategy_evaluations"]["PA"]["outcome"]="SIGNAL"
        r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"PA_SIGNAL_WITHOUT_EVENT_BIRTH");self.assertEqual(r["verified_replayed_bars"],0)
        e=envelope();del e["steps"][0]["strategy_evaluations"]["G"]["expected_birth_event_ids"]
        self.assertEqual(replay_initial_30(e)["gap"]["reason"],"G_EXPECTED_BIRTH_INVENTORY_MISSING_OR_INVALID")
        e=envelope(True);e["steps"][0]["strategy_evaluations"]["PA"]["expected_birth_event_ids"]=[]
        self.assertEqual(replay_initial_30(e)["gap"]["reason"],"PA_BIRTH_INVENTORY_MISMATCH")
        e=envelope();del e["warmup_evidence"]["source_signature"]
        self.assertEqual(replay_initial_30(e)["reason"],"WARMUP_NOT_VERIFIED_BEFORE_FIRST_BAR")

    def test_30_verified_prefixes_replayed(self):
        p=replay_initial_30(envelope())
        self.assertEqual(p["status"],"COMPLETED")
        self.assertEqual(p["verified_replayed_bars"],30)
        self.assertEqual(len(p["events"]),0)

    def test_unavailable_calendar_or_warmup_not_run(self):
        a=envelope();a["calendar_evidence"]["verified"]=False
        self.assertEqual(replay_initial_30(a)["status"],"NOT_RUN")
        b=envelope();b["warmup_evidence"]["last_bar_end"]=STAMP(2)
        self.assertEqual(replay_initial_30(b)["status"],"NOT_RUN")

    def test_missing_middle_receipt_stops_causal_chain(self):
        e=envelope();del e["steps"][5]
        r=replay_initial_30(e)
        self.assertEqual(r["status"],"PARTIAL")
        self.assertEqual(r["verified_replayed_bars"],5)
        self.assertEqual(r["gap"]["reason"],"MISSING_EXPECTED_BAR_RECEIPT")
        self.assertEqual(r["gap"]["downstream_status"],"NOT_RUN")

    def test_no_current_zones_used_retrospectively(self):
        e=envelope(True);e["steps"][0]["births"][0]["zone_confirmed_at"]=STAMP(15)
        r=replay_initial_30(e)
        self.assertEqual(r["status"],"NOT_RUN")
        self.assertEqual(r["gap"]["reason"],"ZONE_NOT_FROZEN_BEFORE_SIGNAL")

    def test_explicit_independent_outcomes_not_assumed(self):
        a=envelope();a["steps"][4]["strategy_evaluations"]["G"]["status"]="NOT_RUN"
        r=replay_initial_30(a)
        self.assertEqual(r["verified_replayed_bars"],4)
        self.assertEqual(r["gap"]["reason"],"G_STRATEGY_NOT_FULLY_EVALUATED")

    def test_rehashed_freeze_must_match_verified_prior_data(self):
        for field,value in (("frozen_prefix_sha256","b"*64),("frozen_data_snapshot_id","wrong"),("frozen_data_evidence_id","wrong")):
            e=envelope(True);first=e["steps"][0];b=first["births"][0];b[field]=value;b["frozen_birth_binding_sha256"]=frozen_birth_binding(b,first)
            r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"FROZEN_DATA_PREFIX_OR_SOURCE_BINDING_MISMATCH");self.assertEqual(r["verified_replayed_bars"],0)
        e=envelope(True);del e["warmup_evidence"]["prefix_sha256"]
        self.assertEqual(replay_initial_30(e)["reason"],"WARMUP_NOT_VERIFIED_BEFORE_FIRST_BAR")
        e=envelope(True);first=e["steps"][0];b=first["births"][0];b["frozen_snapshot_as_of"]=STAMP(-1);b["frozen_birth_binding_sha256"]=frozen_birth_binding(b,first)
        self.assertEqual(replay_initial_30(e)["gap"]["reason"],"FROZEN_SNAPSHOT_NOT_EXACT_FREEZE_CUTOFF")

    def test_valid_birth_resolves_exact_committed_root_not_future_root(self):
        e=envelope(True);steps=e["steps"];first=steps[0];b=first["births"].pop();first["strategy_evaluations"]["PA"]["outcome"]="NO_SIGNAL";first["strategy_evaluations"]["PA"]["expected_birth_event_ids"]=[]
        for step in steps:step["active_event_transitions"]=[]
        second,third=steps[1:3];second["prefix_sha256"]="c"*64;third["strategy_evaluations"]["PA"]["outcome"]="SIGNAL"
        b.update(zone_confirmed_at=STAMP(2),zone_frozen_at=STAMP(2),target_evidence_as_of=STAMP(3),event_snapshot_as_of=STAMP(3),
                 frozen_snapshot_as_of=STAMP(2),frozen_prefix_sha256=second["prefix_sha256"],frozen_data_snapshot_id=second["snapshot_id"],
                 frozen_data_evidence_id=second["data_evidence_id"],strategy_evidence_id="PA-3")
        b["event"]=make_event(instrument="SYNTHETIC",timeframe="D1",zone_id="Z",strategy="PA",direction="long",signal_time=STAMP(3),frozen=b["event"]["frozen"],ttl=4,status="WAIT_ENTRY")
        third["births"]=[b];third["strategy_evaluations"]["PA"]["expected_birth_event_ids"]=[b["event"]["event_id"]];b["frozen_birth_binding_sha256"]=frozen_birth_binding(b,third)
        for step in steps[3:7]:
            step["active_event_transitions"]=[{"event_id":b["event"]["event_id"],"version":1,"verified":True,"as_of":step["as_of"],"snapshot_id":step["snapshot_id"],"evidence_id":"later-"+step["as_of"],"frozen_birth_binding_sha256":b["frozen_birth_binding_sha256"],"verified_flags":{"entry_touch":False,"invalidated":False}}]
        r=replay_initial_30(e);self.assertEqual(r["status"],"COMPLETED");self.assertEqual(r["events"][0]["historical_freeze"]["frozen_data_snapshot_id"],second["snapshot_id"])
        b["frozen_prefix_sha256"]=third["prefix_sha256"];b["frozen_birth_binding_sha256"]=frozen_birth_binding(b,third)
        r=replay_initial_30(e);self.assertEqual(r["verified_replayed_bars"],2);self.assertEqual(r["gap"]["reason"],"FROZEN_DATA_PREFIX_OR_SOURCE_BINDING_MISMATCH")

    def test_approved_frame_runner_rejects_rehashed_forged_warmup(self):
        import pandas as pd
        from src.production.integration.runner import _replay_receipts
        from src.production.integration.pa_adapter import historical_prefix_digests
        e=envelope(True);f=pd.DataFrame([dict(open=100,high=101,low=99,close=100,is_closed=True)]*31,index=pd.DatetimeIndex([STAMP(i) for i in range(31)]));c=f.index[-1]
        def digest(t):return historical_prefix_digests({"D1":f},t)["D1"]
        for step in e["steps"]:step["prefix_sha256"]=digest(step["as_of"])
        first=e["steps"][0];b=first["births"][0]
        def bind_warmup(value):
            e["warmup_evidence"]["prefix_sha256"]=value;b["frozen_prefix_sha256"]=value;b["frozen_birth_binding_sha256"]=frozen_birth_binding(b,first)
            for step in e["steps"][1:5]:step["active_event_transitions"][0]["frozen_birth_binding_sha256"]=b["frozen_birth_binding_sha256"]
        asset={"instrument_id":"SYNTHETIC","required_execution":["D1"]}
        bind_warmup(digest(STAMP(0)));r=_replay_receipts(e,asset,{"D1":f},c,"rules");self.assertEqual(r["status"],"COMPLETED",r)
        bind_warmup("f"*64);self.assertEqual(replay_initial_30(e)["status"],"COMPLETED") # integrity-only layer, no raw frame available
        r=_replay_receipts(e,asset,{"D1":f},c,"rules");self.assertEqual(r["status"],"NOT_RUN")
        self.assertEqual(r["period_receipts"]["D1"]["reason"],"REPLAY_WARMUP_PREFIX_DIGEST_NOT_APPROVED_FRAME")
        # No births does not waive the raw warmup proof.
        empty=envelope(False)
        for step in empty["steps"]:step["prefix_sha256"]=digest(step["as_of"])
        empty["warmup_evidence"]["prefix_sha256"]=digest(STAMP(0))
        self.assertEqual(_replay_receipts(empty,asset,{"D1":f},c,"rules")["status"],"COMPLETED")
        del empty["warmup_evidence"]["prefix_sha256"]
        q=_replay_receipts(empty,asset,{"D1":f},c,"rules");self.assertEqual(q["period_receipts"]["D1"]["reason"],"REPLAY_WARMUP_PREFIX_DIGEST_NOT_APPROVED_FRAME")

    def test_valid_event_replay_expiry_and_frozen_evidence(self):
        e=envelope(True);r=replay_initial_30(e)
        self.assertEqual(r["status"],"COMPLETED")
        self.assertEqual(len(r["events"]),1);x=r["events"][0]
        self.assertEqual(x["status"],"EXPIRED")
        self.assertEqual(x["age"],4)
        self.assertEqual(x["historical_freeze"]["zone_frozen_at"],STAMP(0))
        self.assertIsNone(x["actual_fill"]);self.assertIsNone(x["actual_pnl"])

    def test_frozen_commitment_and_identity_reject_tamper(self):
        for field,value,reason in (("event_id","wrong","EVENT_CANONICAL_ID_MISMATCH"),
                                   ("technical_only",False,"EVENT_NOT_FRESH_TECHNICAL_SCENARIO"),
                                   ("ttl",True,"EVENT_TTL_OR_DIRECTION_INVALID")):
            e=envelope(True);e["steps"][0]["births"][0]["event"][field]=value
            r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],reason);self.assertEqual(r["verified_replayed_bars"],0)
        e=envelope(True);e["steps"][0]["births"][0]["event"]["frozen"]["target"]=119
        r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"FROZEN_BIRTH_BINDING_MISSING_OR_MISMATCH")
        e=envelope(True);e["steps"][0]["births"][0]["event"]["frozen"]["target"]=80
        r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"FROZEN_PLAN_PRICE_ORDER_INVALID")

    def test_transition_cannot_be_reused_for_changed_frozen_birth(self):
        e=envelope(True);first=e["steps"][0];birth=first["births"][0]
        birth["event"]["frozen"]["target"]=119;birth["frozen_birth_binding_sha256"]=frozen_birth_binding(birth,first)
        r=replay_initial_30(e);self.assertEqual(r["verified_replayed_bars"],1)
        self.assertEqual(r["gap"]["reason"],"TRANSITION_FROZEN_BIRTH_BINDING_MISMATCH")
        self.assertEqual(r["events"][0]["age"],0)

    def test_malformed_birth_and_event_fail_closed(self):
        for field,value,reason in (("birth",[],"BIRTH_RECORD_TYPE_INVALID"),("event",[],"EVENT_RECORD_TYPE_INVALID"),
                                   ("version",True,"EVENT_ID_STATE_OR_VERSION_INVALID"),("version",1.0,"EVENT_ID_STATE_OR_VERSION_INVALID"),
                                   ("status",[],"EVENT_ID_STATE_OR_VERSION_INVALID")):
            e=envelope(True);birth=e["steps"][0]["births"][0]
            if field=="birth":e["steps"][0]["births"][0]=value
            elif field=="event":birth["event"]=value
            else:birth["event"][field]=value
            r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],reason);self.assertEqual(r["verified_replayed_bars"],0)
        e=envelope(True);e["steps"][1]["active_event_transitions"][0]["version"]=True
        r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"TRANSITION_EVENT_VERSION_MISMATCH")
        e=envelope(True);e["steps"][1]["active_event_transitions"]=[[]]
        r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"ACTIVE_TRANSITION_RECORD_TYPE_INVALID")

    def test_canonical_constructor_errors_and_huge_price_fail_closed(self):
        from unittest.mock import patch
        e=envelope(True)
        with patch("src.production.lifecycle.recovery.make_event",side_effect=TypeError("invalid canonical input")):
            r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"EVENT_CANONICAL_CONSTRUCTION_INVALID")
        e=envelope(True);e["steps"][0]["births"][0]["event"]["frozen"]["target"]=10**1000
        r=replay_initial_30(e);self.assertEqual(r["gap"]["reason"],"FROZEN_PLAN_PRICE_INVALID")

    def test_malformed_persisted_historical_freeze_fail_closed(self):
        e=envelope(True);e["steps"][1]["active_event_transitions"]=[]
        event=replay_initial_30(e)["events"][0]
        for bad in (None,[],"forged",{}):
            event["historical_freeze"]=bad
            r=recover_existing_event(event,rules_hash="rules")
            self.assertEqual(r["reason"],"FROZEN_EVENT_EVIDENCE_TYPE_INVALID");self.assertEqual(r["processed_new_bars"],0)
        self.assertEqual(recover_existing_event([],rules_hash="rules")["reason"],"EVENT_RECORD_TYPE_INVALID")

    def test_persisted_event_geometry_cannot_change_under_same_version(self):
        e=envelope(True);e["steps"][1]["active_event_transitions"]=[]
        r=replay_initial_30(e);event=r["events"][0];event["frozen"]["target"]=119
        result=recover_existing_event(event,rules_hash="rules")
        self.assertEqual(result["reason"],"FROZEN_EVENT_CONTENT_OR_VERSION_CHANGED")
        self.assertEqual(result["processed_new_bars"],0)

    def test_missing_transition_freezes_age_no_later_jump(self):
        e=envelope(True);e["steps"][2]["active_event_transitions"]=[]
        r=replay_initial_30(e)
        self.assertEqual(r["status"],"PARTIAL")
        self.assertEqual(r["verified_replayed_bars"],2)
        self.assertEqual(r["events"][0]["age"],1)
        self.assertEqual(r["gap"]["reason"],"ACTIVE_EVENT_RECEIPTS_INCOMPLETE_OR_EXTRA")

    def test_future_snapshot_and_hash_changed(self):
        e=envelope();e["steps"].append({**e["steps"][-1],"as_of":STAMP(31)})
        self.assertEqual(replay_initial_30(e)["status"],"NOT_RUN")
        with tempfile.TemporaryDirectory() as d:
            saved=persist_replay_receipt(d,envelope())
            p=Path(saved["archive"])/"evidence.json"
            self.assertEqual(load_replay_evidence(p,saved["evidence_sha256"])["instrument_id"],"SYNTHETIC")
            changed=json.loads(p.read_text());changed["rules_hash"]="tampered";p.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError,"HASH_MISMATCH"):
                load_replay_evidence(p,saved["evidence_sha256"])

    def test_archive_authorization_and_append_only(self):
        e=envelope()
        with tempfile.TemporaryDirectory() as d:
            e["archival_allowed"]=False
            with self.assertRaises(ValueError):persist_replay_receipt(d,e)
            e["archival_allowed"]=True
            result=persist_replay_receipt(d,e)
            self.assertTrue(Path(result["archive"],"replay_receipt.json").is_file())
            with self.assertRaises(FileExistsError):persist_replay_receipt(d,e)

    def test_no_future_bar_and_market_path_ambiguity(self):
        e=envelope(True)
        e["steps"][1]["bar"].update(high=125,low=89)
        r=replay_initial_30(e)
        self.assertEqual(r["status"],"PARTIAL")
        self.assertEqual(r["gap"]["reason"],"EVENT_PATH_OR_STATUS_UNRESOLVED")
        self.assertEqual(r["events"][0]["age"],0)

if __name__=="__main__":unittest.main()
