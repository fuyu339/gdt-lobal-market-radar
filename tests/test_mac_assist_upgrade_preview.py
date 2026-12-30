"""Preview existing agent upgrade entirely locally; no provider or launchd."""
import json,os,plistlib,subprocess,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from deploy.macos.simple_backup_launchd import prepare_assist_upgrade
from src.research_simplified.hybrid_simple_drive_oauth import SCOPE

class TestMacAssistUpgradePreview(TestCase):
    def test_reuse_existing_private_agent_without_activation(self):
        with TemporaryDirectory() as d:
            root=Path(d);state=root/'state';state.mkdir(mode=0o700)
            repo=root/'candidate';repo.mkdir()
            subprocess.run(['git','init','-q',str(repo)],check=True)
            (repo/'readme').write_text('fixture')
            subprocess.run(['git','-C',str(repo),'add','readme'],check=True)
            subprocess.run(['git','-C',str(repo),'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','fixture'],check=True)
            sha=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
            creds=root/'credentials';creds.mkdir(mode=0o700)
            c=creds/'gdt-drive-oauth.json';c.write_text(json.dumps({'schema':'GDT_DRIVE_FOLDER_OAUTH_V1','folder_id':'FIXTURE_FOLDER',
                'scope':SCOPE,'client_id':'fixture.apps.googleusercontent.com','client_secret':'SYNTHETIC_NOT_REAL','refresh_token':'SYNTHETIC_NOT_REAL','created_at_utc':'2022-01-01T00:00:00Z'}));c.chmod(0o600)
            existing=root/'old.plist';obj={'Label':'com.gdt.private-daily-backup',
                'ProgramArguments':[sys.executable,'-B','-m','src.research_simplified.hybrid_simple_backup','pull',
                    '--state',str(state),'--credentials',str(creds),'--database','current-product.sqlite'],
                'WorkingDirectory':str(repo),'StartInterval':3600,'RunAtLoad':True,'Umask':0o077}
            existing.write_bytes(plistlib.dumps(obj));original=existing.read_bytes()
            gh=root/'gh';gh.write_text('#!/bin/sh\nexit 99\n');gh.chmod(0o700)
            out=state/'assist-preview.plist';res=prepare_assist_upgrade(existing,repo,sha,gh,out,
                github_repo='fixture/repo',workflow='daily.yml')
            self.assertEqual(res['status'],'MAC_ASSIST_PREVIEW_READY_NOT_INSTALLED')
            self.assertEqual(res['dispatch_calls'],0);self.assertEqual(existing.read_bytes(),original)
            self.assertEqual(os.stat(out).st_mode&0o777,0o600)
            preview=plistlib.loads(out.read_bytes());self.assertEqual(preview['StartInterval'],3600)
            self.assertEqual(preview['ProgramArguments'][3:5],['src.research_simplified.hybrid_simple_mac_recovery','assist'])
            self.assertNotIn('SYNTHETIC_NOT_REAL',str(preview));self.assertNotIn('FIXTURE_FOLDER',str(res))
            with self.assertRaisesRegex(ValueError,'ASSIST_PREVIEW_PRIVATE_NEW_PATH'):
                prepare_assist_upgrade(existing,repo,sha,gh,out,github_repo='fixture/repo',workflow='daily.yml')
