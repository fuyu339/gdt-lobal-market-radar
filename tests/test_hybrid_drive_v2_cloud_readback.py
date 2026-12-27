"""No network: strict private pin/version receipt and hosted wrapper checks."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import yaml
from src.research_simplified import hybrid_drive_v2_cloud_readback as c
from src.research_simplified import hybrid_drive_probe_v2 as v
from src.research_simplified import hybrid_drive_immutable as d


class TestHostedV2(unittest.TestCase):
    def setUp(self):
        self.folder = "TEST_PRIVATE_FOLDER"
        self.slot = "TEST_V2_PRIVATE_SLOT"
        self.cred = dict(schema=c.p.SCHEMA, scope=c.p.SCOPE, folder_id=self.folder,
                         client_id="TEST.apps.googleusercontent.com",
                         client_secret="TEST_SECRET", refresh_token="TEST_REFRESH",
                         created_at_utc="2026-12-27T00:00:00+00:00")
        self.pin = v.make_pin(self.folder, self.slot, "2026-12-27T00:00:00+00:00")
        self.records = v.verify_pin(self.pin, self.folder)
        self.obs = dict(schema=v.RECOVERY_SCHEMA, folder_id=self.folder, slot=self.slot,
                        pin_sha256=d.sha(d.canonical(self.pin)), winner_sha256=self.pin["contenders"][0]["sha256"],
                        object_version="1", byte_exact=True, contention_proved=False, within_60s=None,
                        API_authorization=False, M5="LOCKED")
        sha = "a"*40
        self.env = dict(GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted", GITHUB_EVENT_NAME="workflow_dispatch",
                        GITHUB_REPOSITORY=c.REPO, GITHUB_REF=c.REF, GITHUB_ACTOR=c.OWNER,
                        GITHUB_TRIGGERING_ACTOR=c.OWNER, GITHUB_WORKFLOW_REF=c.REPO+"/"+c.WORKFLOW+"@"+c.REF,
                        GITHUB_SHA=sha, GITHUB_WORKFLOW_SHA=sha, REVIEWED_COMMIT=sha,
                        GDT_V2RO_OAUTH_JSON=d.canonical(self.cred).decode(),
                        GDT_V2RO_EXPECTED_FOLDER_ID=self.folder)
        self.set_secret("PIN", self.pin)
        self.set_secret("OBSERVATION", self.obs)
        self.calls = []
        self.refresh_calls = 0
        self.version = "1"

    def set_secret(self, name, obj):
        raw = d.canonical(obj)
        self.env["GDT_V2RO_"+name+"_JSON"] = raw.decode()
        self.env["GDT_V2RO_"+name+"_SHA256"] = d.sha(raw)

    def token(self, body):
        self.refresh_calls += 1
        return dict(token_type="Bearer", scope=c.p.SCOPE, expires_in=3600, access_token="TEST_ACCESS")

    def request(self, method, path, body, ctype):
        self.calls.append((method,path))
        self.assertEqual(method,"GET")
        self.assertIsNone(body)
        if "/permissions?" in path:
            return (200,d.canonical(dict(permissions=[dict(role="owner",type="user",deleted=False)])))
        if path.endswith("?alt=media"):
            return (200,d.canonical(self.records[0]))
        identifier = path.split("?")[0].split("/")[-1]
        obj = dict(id=identifier,trashed=False,shared=False,ownedByMe=True)
        if identifier == self.folder:
            obj.update(mimeType="application/vnd.google-apps.folder",capabilities=dict(canAddChildren=True))
        else:
            self.assertEqual(identifier,self.slot)
            raw=d.canonical(self.records[0])
            obj.update(mimeType="application/json",parents=[self.folder],version=self.version,
                       name="GDT-immutable-"+self.slot+".json",size=str(len(raw)),
                       md5Checksum=hashlib.md5(raw,usedforsecurity=False).hexdigest(),
                       sha256Checksum=d.sha(raw),headRevisionId="synthetic_revision")
        return (200,d.canonical(obj))

    def run_checked(self, **kw):
        rc, proof = c.run(self.env, token_request=self.token, drive_request=self.request, **kw)
        for s in (self.folder,self.slot,"TEST_SECRET","TEST_REFRESH","TEST_ACCESS",self.obs["winner_sha256"]):
            self.assertNotIn(s,json.dumps(proof))
        self.assertIs(proof["API_authorization"],False)
        self.assertEqual(proof["drive_write_calls"],0)
        self.assertEqual(proof["market_API_calls"],0)
        self.assertEqual(proof["original_contention"],"UNKNOWN")
        self.assertEqual(proof["original_60s"],"UNKNOWN")
        self.assertEqual(proof["M5"],"LOCKED")
        return rc,proof

    def test_readback_exact_no_writes(self):
        rc,r = self.run_checked()
        self.assertEqual(rc,0)
        self.assertIs(r["version_verified"],True)
        self.assertIs(r["byte_exact"],True)
        self.assertEqual(self.refresh_calls,1)
        self.assertEqual(len(self.calls),7)

    def test_normalized_bearer_exact_scope_only(self):
        reply=dict(token_type="bearer",scope=" "+c.p.SCOPE+" ",expires_in=3600,access_token="TEST_ACCESS")
        self.assertEqual(c._refresh_same_scope(self.cred,lambda _:reply),"TEST_ACCESS")
        with self.assertRaises(PermissionError):
            c._refresh_same_scope(self.cred,lambda _:{**reply,"scope":c.p.SCOPE+" https://www.googleapis.com/auth/drive"})

    def test_host_guard_before_network(self):
        self.env["GITHUB_TRIGGERING_ACTOR"]="foreign"
        self.assertEqual(self.run_checked()[0],3)
        self.assertEqual(self.refresh_calls,0)
        self.assertEqual(self.calls,[])

    def test_original_names_do_not_authorize_v2_readback(self):
        for n in c.SECRETS:
            self.env.pop(n)
        self.env["GDT_DRIVE_OAUTH_JSON"]=d.canonical(self.cred).decode()
        self.env["GDT_DRIVE_EXPECTED_FOLDER_ID"]=self.folder
        self.assertEqual(self.run_checked()[0],3)
        self.assertEqual(self.refresh_calls,0)
        self.assertFalse(self.calls)

    def test_tampered_hash_before_network(self):
        self.env["GDT_V2RO_PIN_SHA256"]="0"*64
        self.assertEqual(self.run_checked()[0],3)
        self.assertEqual(self.refresh_calls,0)

    def test_observation_wrong_folder_before_network(self):
        self.obs["folder_id"]="incorrect_folder"
        self.set_secret("OBSERVATION",self.obs)
        self.assertEqual(self.run_checked()[0],3)
        self.assertEqual(self.refresh_calls,0)

    def test_fabricated_original_race_proof_rejected(self):
        self.obs["contention_proved"]=True
        self.set_secret("OBSERVATION",self.obs)
        self.assertEqual(self.run_checked()[0],3)
        self.assertEqual(self.refresh_calls,0)

    def test_version_changed_since_mac_observation(self):
        self.version="2"
        self.assertEqual(self.run_checked()[0],3)
        self.assertEqual(self.refresh_calls,1)

    def test_deadline_blocks_before_read(self):
        values=iter([100.,161.])
        self.assertEqual(self.run_checked(clock=lambda:next(values))[0],3)
        self.assertEqual(self.calls,[])

    def test_stable_new_version_does_not_match_old_pin_observation(self):
        self.obs["object_version"]="1";self.set_secret("OBSERVATION",self.obs)
        self.version="2"
        rc,r=self.run_checked()
        self.assertEqual(rc,3)
        self.assertEqual(r["original_60s"],"UNKNOWN")
    def test_child_acl_denial_before_media(self):
        original=self.request
        def denied(method,path,body,ctype):
            if path.startswith("/drive/v3/files/"+self.slot+"/permissions?"):
                return 200,d.canonical({"permissions":[{"role":"reader","type":"user"}]})
            return original(method,path,body,ctype)
        rc,r=c.run(self.env,token_request=self.token,drive_request=denied)
        self.assertEqual(rc,3);self.assertEqual(r["drive_write_calls"],0);self.assertEqual(self.calls,[])
    def test_scope_mismatch(self):
        self.cred["scope"]="https://www.googleapis.com/auth/drive"
        self.env["GDT_V2RO_OAUTH_JSON"]=d.canonical(self.cred).decode()
        self.assertEqual(self.run_checked()[0],3)
        self.assertEqual(self.refresh_calls,0)


class TestWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).resolve().parents[1]
        path=root/"deploy/cloud/reviewed-synthetic-actions/gdt-drive-v2-independent-readback.yml"
        if not path.exists():
            path=root/c.WORKFLOW
        cls.text=path.read_text()
        cls.workflow=yaml.safe_load(cls.text)
        cls.job=cls.workflow["jobs"]["probe"]
        cls.body=cls.job["steps"][1]["run"].split("<<'PY'\n",1)[1].rsplit("\nPY",1)[0]

    def test_owner_protected_manual_no_actions(self):
        self.assertEqual(set(self.workflow.get("on",self.workflow.get(True))),{"workflow_dispatch"})
        self.assertEqual(self.workflow["permissions"],{"contents":"read"})
        self.assertEqual(self.job["environment"],c.ENVIRONMENT)
        self.assertIn("github.triggering_actor == 'fuyu339'",self.job["if"])
        self.assertIn("inputs.reviewed_commit == github.sha",self.job["if"])
        self.assertTrue(all("uses" not in k for k in self.job["steps"]))
        self.assertEqual(self.text.count("secrets."),6)
        self.assertNotIn("upload-artifact",self.text)

    def test_dedicated_environment_and_unique_names(self):
        names=set(c.SECRETS)
        self.assertEqual(len(names),6)
        self.assertTrue(all(x.startswith("GDT_V2RO_") for x in names))
        import re
        self.assertEqual(set(re.findall(r"secrets\.([A-Z0-9_]+)",self.text)),names)
        root=Path(__file__).resolve().parents[1]/".github/workflows"
        if not root.exists():root=Path(__file__).resolve().parents[1]/"deploy/cloud/reviewed-synthetic-actions"
        for path in root.glob("*.yml"):
            if path.name==Path(c.WORKFLOW).name:continue
            data=path.read_text()
            self.assertNotIn("gdt-drive-v2-readonly",data)
            self.assertFalse(any(n in data for n in names))
        self.assertEqual(self.workflow["concurrency"]["group"],"gdt-drive-synthetic-probe")

    def test_wrapper_ignores_child_extra_and_stderr(self):
        data=c._proof("V2_HOSTED_INDEPENDENT_READBACK_OK",byte_exact=True,version_verified=True,
                      private_pin_and_observation_hash_verified=True,current_read_within_60s=True,
                      elapsed_seconds=5.0,extra="TEST_SECRET")
        output=io.StringIO()
        with patch.dict(os.environ,{"RUNNER_TEMP":"/tmp","GDT_V2RO_OAUTH_JSON":"TEST_SECRET"},clear=True),\
                patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,json.dumps(data).encode(),b"TEST_SECRET")) as run,\
                contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as e:
                exec(compile(self.body,"wrapper","exec"),{"__name__":"__main__"})
            self.assertEqual(e.exception.code,0)
            self.assertNotIn("TEST_SECRET",repr(run.call_args.args[0]))
            self.assertEqual(run.call_args.kwargs["env"]["GDT_V2RO_OAUTH_JSON"],"TEST_SECRET")
        self.assertNotIn("TEST_SECRET",output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["original_60s"],"UNKNOWN")

    def test_wrapper_rejects_claim_beyond_sixty(self):
        data=c._proof("V2_HOSTED_INDEPENDENT_READBACK_OK",byte_exact=True,version_verified=True,
                      private_pin_and_observation_hash_verified=True,current_read_within_60s=True,
                      elapsed_seconds=61.0)
        output=io.StringIO()
        with patch.dict(os.environ,{"RUNNER_TEMP":"/tmp"},clear=True),\
                patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,json.dumps(data).encode(),b"")),\
                contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as e:
                exec(compile(self.body,"wrapper","exec"),{"__name__":"__main__"})
            self.assertEqual(e.exception.code,3)


if __name__ == "__main__":
    unittest.main()
