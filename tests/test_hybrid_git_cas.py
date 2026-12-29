"""Real disposable bare repo and independent clones. No network or secrets."""
from datetime import datetime, timezone, timedelta
import concurrent.futures
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

from src.research_simplified import hybrid_coordination as c
from src.research_simplified.hybrid_git_cas import GitCAS, REF, FILE

NOW=datetime(2026,1,3,tzinfo=timezone.utc)
def at(seconds=0): return (NOW+timedelta(seconds=seconds)).isoformat()
A="a"*64
B="b"*64

def init(_):
    return c.initialize(owner="cloud",at=at(),rolling_attempts=[],
                        independently_verified_ledger_sha=A,public_head=None,
                        independently_verified_public_head_sha=B)

class GitTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.remote=self.root/"canonical.git"
        self.git("init","--bare",str(self.remote))
        self.a=self.root/"a"; self.b=self.root/"b"
        for p in (self.a,self.b):
            self.git("clone","--no-local",str(self.remote),str(p))
            p.chmod(0o700)
        self.first=GitCAS(self.a,test_local_bare=True)
        self.second=GitCAS(self.b,test_local_bare=True)

    def git(self,*args):
        p=subprocess.run(["git",*args],capture_output=True,check=True)
        return p.stdout.decode().strip()

    def bootstrap(self):
        empty=self.first.read()
        receipt=self.first.compare_exchange(empty,init,bootstrap=True)
        self.assertFalse(receipt.may_authorize_actual_io)
        self.assertEqual(receipt.backend,"LOCAL_BARE_TEST")
        return receipt.snapshot

    def test_real_first_ref_and_reopen(self):
        base=self.bootstrap()
        self.assertEqual(self.second.read(),base)
        tree=self.git("--git-dir",str(self.remote),"ls-tree",REF,"--name-only")
        self.assertEqual(tree,FILE)
        parents=self.git("--git-dir",str(self.remote),"rev-list","--parents","-n","1",REF)
        self.assertEqual(parents,base.oid)
        with self.assertRaisesRegex(ValueError,"BOOTSTRAP"):
            self.second.compare_exchange(base,init,bootstrap=True)

    def test_real_concurrent_same_old_head_push_one_wins(self):
        base=self.bootstrap()
        barrier=threading.Barrier(2)
        class Gate(GitCAS):
            def _invoke(self,*args,**kwargs):
                if args[0]=="push":
                    barrier.wait(timeout=10)
                return super()._invoke(*args,**kwargs)
        stores=[Gate(self.a,test_local_bare=True),Gate(self.b,test_local_bare=True)]
        # Same logical transaction: unique commit nonce prevents Git identical
        # commit success being misread as two successful reservations.
        def compete(store):
            try:
                receipt=store.compare_exchange(base,lambda s:c.begin(s,actor="cloud",
                                      run_id="cloud-2026-01-03-01",at=at()))
                self.assertFalse(receipt.may_authorize_actual_io)
                return "WON"
            except ValueError as e:
                return str(e)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(compete,stores))
        self.assertEqual(sorted(result),["GIT_CAS_PUSH_REJECTED_OR_UNCERTAIN","WON"])
        final=self.first.read()
        self.assertEqual(final.state["generation"],1)
        self.assertEqual(final.state["active"]["run_id"],"cloud-2026-01-03-01")
        self.assertEqual(self.second.read(),final)
        parents=self.git("--git-dir",str(self.remote),"rev-list","--parents","-n","1",REF)
        self.assertEqual(parents.split(),[final.oid,base.oid])

    def test_real_landed_but_readback_failed_not_permission(self):
        base=self.bootstrap()
        class Lost(GitCAS):
            reads=0
            def read(self):
                self.reads+=1
                if self.reads==2:
                    raise ValueError("GIT_CAS_READBACK_UNCERTAIN")
                return super().read()
        uncertain=Lost(self.a,test_local_bare=True)
        with self.assertRaisesRegex(ValueError,"READBACK_UNCERTAIN"):
            uncertain.compare_exchange(base,lambda s:c.begin(s,actor="cloud",
                                  run_id="cloud-2026-01-03-01",at=at()))
        self.assertEqual(self.second.read().state["generation"],1)
        with self.assertRaisesRegex(ValueError,"CONFLICT"):
            self.second.compare_exchange(base,lambda s:c.begin(s,actor="cloud",
                                  run_id="cloud-2026-01-03-01",at=at()))

    def test_extra_metadata_and_scope_rejected_before_write(self):
        base=self.bootstrap()
        def invalid(s):
            new=c.begin(s,actor="cloud",run_id="cloud-2026-01-03-01",at=at())
            new["unexpected"]=[12345]
            return new
        with self.assertRaisesRegex(ValueError,"FIELDS"):
            self.second.compare_exchange(base,invalid)
        self.assertEqual(self.first.read(),base)
        with self.assertRaisesRegex(ValueError,"MODE"):
            GitCAS(self.a)
        with self.assertRaisesRegex(ValueError,"REPO_SCOPE"):
            GitCAS(self.a,production_reviewed=True)

    def test_reopen_reserve_and_finish_uses_verified_head(self):
        base=self.bootstrap()
        opened=self.second.compare_exchange(base,lambda s:c.begin(s,actor="cloud",
                                run_id="cloud-2026-01-03-01",at=at())).snapshot
        booked=self.first.compare_exchange(opened,lambda s:c.reserve(s,actor="cloud",
                                run_id="cloud-2026-01-03-01",credits=2,at=at())).snapshot
        with self.assertRaisesRegex(ValueError,"MINUTE_BUDGET"):
            self.second.compare_exchange(booked,lambda s:c.reserve(s,actor="cloud",
                                run_id="cloud-2026-01-03-01",credits=6,at=at()))
        closed=self.second.compare_exchange(booked,lambda s:c.finish(s,actor="cloud",
                                run_id="cloud-2026-01-03-01",at=at(1))).snapshot
        self.assertIsNone(closed.state["active"])
        moved=self.first.compare_exchange(closed,lambda s:c.handoff(s,actor="cloud",
                          new_owner="mac",at=at(2),stopped_job_proof_sha=A,
                          verified_usage_proof_sha=B,unaccounted_rolling_credits=0)).snapshot
        self.assertEqual(moved.state["owner"],"mac")
        self.assertEqual(sum(x["credits"] for x in moved.state["attempts"]),2)
