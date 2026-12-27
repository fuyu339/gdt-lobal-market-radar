"""Synthetic workflow wrapper contracts; no credentials/provider/network."""
from pathlib import Path
import ast,contextlib,hashlib,io,json,os,subprocess,unittest
from unittest import mock
import yaml

class DriveRecoveryWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).resolve().parents[1]/'.github/workflows/gdt-drive-synthetic-recovery.yml'
        cls.text=path.read_text()
        cls.workflow=yaml.safe_load(cls.text)
        cls.job=cls.workflow['jobs']['probe']
        cls.steps=cls.job['steps']
        cls.body=cls.steps[1]['run'].split("<<'PY'\n",1)[1].rsplit('\nPY',1)[0]
        cls.receipt=json.dumps({'schema':'GDT_SYNTHETIC_DRIVE_PROBE_RECEIPT_V1','folder_id':'SYNTHETIC_FOLDER_PIN','slot':'SYNTHETIC_SLOT_ONLY','winner_sha256':'a'*64})
        cls.env={'GDT_DRIVE_OAUTH_JSON':json.dumps({'schema':'GDT_DRIVE_FOLDER_OAUTH_V1','scope':'https://www.googleapis.com/auth/drive.file','folder_id':'SYNTHETIC_FOLDER_PIN','client_id':'fake','client_secret':'FAKE_NOT_SECRET','refresh_token':'FAKE_NOT_TOKEN'}),'GDT_DRIVE_EXPECTED_FOLDER_ID':'SYNTHETIC_FOLDER_PIN','GDT_DRIVE_SYNTHETIC_RECEIPT_JSON':cls.receipt,'GDT_DRIVE_SYNTHETIC_RECEIPT_SHA256':hashlib.sha256(cls.receipt.encode()).hexdigest(),'RUNNER_TEMP':'/tmp','GITHUB_REPOSITORY':'fuyu339/gdt-lobal-market-radar','GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_ACTOR':'fuyu339'}
        cls.proof={'status':'SYNTHETIC_DRIVE_RESTART_READBACK_OK','byte_exact':True,'API_authorization':False,'market_API_calls':0,'M5':'LOCKED','formal_trade_eligible':False,'extra':'FAKE_NOT_SECRET'}
    def wrapper(self,e,p,rc,want,call):
        out=io.StringIO()
        with mock.patch.dict(os.environ,e,clear=True),mock.patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],rc,json.dumps(p).encode(),b'FAKE_NOT_SECRET')) as run,contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ex:exec(compile(self.body,'workflow-wrapper','exec'),{'__name__':'__main__'})
            self.assertEqual(ex.exception.code,want)
            self.assertEqual(run.called,call)
            if run.called:
                args=run.call_args.args[0]
                self.assertEqual(args[-3:],['--ci','--authorize-synthetic-probe','--recover'])
                self.assertNotIn('FAKE_NOT_TOKEN',repr(args))
                self.assertEqual(run.call_args.kwargs['env']['GDT_DRIVE_SYNTHETIC_RECEIPT_JSON'],e['GDT_DRIVE_SYNTHETIC_RECEIPT_JSON'])
                self.assertNotIn('GDT_DRIVE_SYNTHETIC_RECEIPT_SHA256',run.call_args.kwargs['env'])
        for x in ('FAKE_NOT','SYNTHETIC_FOLDER_PIN','SYNTHETIC_SLOT_ONLY','a'*64):
            self.assertNotIn(x,out.getvalue())
    def test_static_policy(self):
        self.assertEqual(set(self.workflow.get('on',self.workflow.get(True))),{'workflow_dispatch'})
        self.assertEqual(self.workflow['permissions'],{'contents':'read'})
        self.assertEqual(self.job['environment'],'gdt-drive-synthetic-probe')
        self.assertEqual(self.workflow['concurrency']['group'],'gdt-drive-synthetic-probe')
        self.assertIn("github.actor == 'fuyu339'",self.job['if'])
        self.assertIn("github.triggering_actor == 'fuyu339'",self.job['if'])
        self.assertIn("inputs.reviewed_commit == github.sha",self.job['if'])
        self.assertEqual(len(self.steps),2)
        self.assertTrue(all('uses' not in k for k in self.steps))
        self.assertEqual(self.text.count('secrets.'),4)
        self.assertNotIn('upload-artifact',self.text)
        ast.parse(self.body)
    def test_valid_readback_no_secret_log(self):
        self.wrapper(self.env,self.proof,0,0,True)
    def test_mismatched_folder(self):
        self.wrapper(self.env|{'GDT_DRIVE_EXPECTED_FOLDER_ID':'DIFFERENT_PIN'},self.proof,0,3,False)
    def test_exact_hash_mismatch(self):
        self.wrapper(self.env|{'GDT_DRIVE_SYNTHETIC_RECEIPT_JSON':self.receipt+' '},self.proof,0,3,False)
    def test_foreign_folder_receipt(self):
        bad=self.receipt.replace('SYNTHETIC_FOLDER_PIN','FOREIGN_FOLDER_PIN')
        self.wrapper(self.env|{'GDT_DRIVE_SYNTHETIC_RECEIPT_JSON':bad,'GDT_DRIVE_SYNTHETIC_RECEIPT_SHA256':hashlib.sha256(bad.encode()).hexdigest()},self.proof,0,3,False)
    def test_api_authorization_false_required(self):
        self.wrapper(self.env,self.proof|{'API_authorization':True},0,3,True)
    def test_byte_exact_required(self):
        self.wrapper(self.env,self.proof|{'byte_exact':False},0,3,True)
    def test_nonzero_secret_output_not_logged(self):
        self.wrapper(self.env,{'status':'FAKE_NOT_TOKEN'},3,3,True)

if __name__=='__main__':unittest.main()
