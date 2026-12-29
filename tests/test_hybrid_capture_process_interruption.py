"""Actual child-process exits, no real provider or key."""
import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing
import sqlite3
from unittest.mock import Mock
from src.research_simplified import hybrid_coordination as c
from src.collectors import hybrid_twelve_current as intake,hybrid_twelve_owner as owner

NOW=datetime(2026,12,26,12,tzinfo=timezone.utc)
PROOFS={'rights_receipt_sha256':'a'*64,'canonical_owner_receipt_sha256':'b'*64}
RAW=json.dumps({'status':'ok','meta':{'symbol':'EUR/JPY','interval':'1day'},'values':[{'datetime':'2026-12-24','open':'2','high':'3','low':'1','close':'2.1'}]}).encode()
def setup(root):
    for name in ('coord','db'):(root/name).mkdir(mode=0o700)
    backend=c.LocalCAS(root/'coord')
    backend.compare_exchange(None,lambda _:c.initialize(owner='cloud',at=NOW.isoformat(),rolling_attempts=[],independently_verified_ledger_sha='a'*64,public_head=None,independently_verified_public_head_sha='b'*64))
def capture(root,mode):
    backend=c.LocalCAS(root/'coord')
    p=intake.plan('G18','D1','2026-12-24','2026-12-25',now=NOW)
    def credential():
        if mode=='BEFORE_TRANSPORT':os._exit(73)
        return 'synthetic-test-key'
    def transport(*args):
        if mode=='AFTER_TRANSPORT_BEFORE_SAVE':os._exit(74)
        return RAW,NOW
    if mode=='AFTER_SAVE_BEFORE_FINISH':
        c.finish=lambda *args,**kw:os._exit(75)
    return owner._run_capture(p,backend,'cloud',root/'db',PROOFS,transport,credential,clock=lambda:NOW,synthetic=True)
class ProcessInterruption(unittest.TestCase):
    def test_actual_child_termination_and_new_process_replay_denial(self):
        for mode,code,captured in [('BEFORE_TRANSPORT',73,False),('AFTER_TRANSPORT_BEFORE_SAVE',74,False),('AFTER_SAVE_BEFORE_FINISH',75,True)]:
            with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
                root=Path(t);setup(root)
                proc=subprocess.run([sys.executable,'-B','-m','tests.test_hybrid_capture_process_interruption',str(root),mode],cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True)
                self.assertEqual(proc.returncode,code,proc.stderr)
                backend=c.LocalCAS(root/'coord');s,sha=backend.read()
                self.assertEqual(len(s['attempts']),1);self.assertIsNotNone(s['active'])
                dbpath=root/'db/current-product.sqlite'
                with closing(sqlite3.connect(dbpath))as db:
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
                    self.assertEqual(db.execute('SELECT status FROM attempts').fetchone(),('CAPTURED'if captured else'RESERVED',))
                    self.assertEqual(db.execute('SELECT count(*) FROM captures').fetchone(),(1 if captured else 0,))
                    rows=db.execute('SELECT source_label FROM rows').fetchall()
                    self.assertEqual(rows,[('2026-12-24',)]if captured else[])
                p=intake.plan('G18','D1','2026-12-24','2026-12-25',now=NOW)
                transport=Mock();cred=Mock()
                with self.assertRaisesRegex(ValueError,'ALREADY_ATTEMPTED'):
                    owner._run_capture(p,backend,'cloud',root/'db',PROOFS,transport,cred,clock=lambda:NOW,synthetic=True)
                transport.assert_not_called();cred.assert_not_called();self.assertEqual(backend.read(),(s,sha))
                print('ACTUAL_PROCESS_EXIT',mode,code,'retained_debit=1','cache_rows='+str(len(rows)),'retry=DENIED')
if __name__=='__main__':capture(Path(sys.argv[1]),sys.argv[2])
