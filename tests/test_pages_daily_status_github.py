import unittest
from datetime import date
from src.production.publication.pages_daily_status_github import REPO,WORKFLOW,SCAN,select
class AutoStatus(unittest.TestCase):
    def runrow(self,i=1):
        return dict(id=i,repository={"full_name":REPO},head_repository={"full_name":REPO},path=WORKFLOW,head_branch="main",event="schedule",run_attempt=1,status="completed",conclusion="success",run_started_at="2026-12-31T21:59:43Z",head_sha="a"*40)
    def jobs(self,i,conclusion="success"):
        return {"total_count":1,"jobs":[dict(name="private",run_id=i,head_sha="a"*40,run_attempt=1,conclusion="success",steps=[dict(name=SCAN,status="completed",conclusion=conclusion)])]}
    def get(self,runs,jobs,parent=1):return select(date(2027,1,1),dict(total_count=len(runs),workflow_runs=runs),jobs,parent,"a"*40)
    def test_eligible_and_skip_seasonal(self):
        rows=[self.runrow(),dict(self.runrow(2),run_started_at="2026-12-31T23:06:20Z")]
        self.assertEqual(self.get(rows,lambda i:self.jobs(i,"skipped" if i==2 else "success")),{date(2027,1,1):"WORKFLOW_SUCCESS"})
        with self.assertRaises(ValueError):self.get(rows,lambda i:self.jobs(i,"skipped" if i==2 else "success"),2)
    def test_wrong_repo_or_manual(self):
        for r in [dict(self.runrow(),event="workflow_dispatch"),dict(self.runrow(),head_repository={"full_name":"elsewhere/repo"})]:
            with self.assertRaises(ValueError):self.get([r],self.jobs)
    def test_partial_and_mismatch(self):
        with self.assertRaises(ValueError):self.get([self.runrow()],lambda i:{"total_count":2,"jobs":[]})
        with self.assertRaises(ValueError):self.get([self.runrow()],lambda i:self.jobs(i+1))
    def test_failed_actual_scan(self):
        r=dict(self.runrow(),conclusion="failure")
        self.assertEqual(self.get([r],lambda i:self.jobs(i,"failure")),{date(2027,1,1):"WORKFLOW_FAILED"})
if __name__=="__main__":unittest.main()
