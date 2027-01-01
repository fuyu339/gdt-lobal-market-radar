from datetime import date,timedelta
from pathlib import Path
import tempfile,unittest,json
from src.production.publication.pages_daily_status_candidate import render,build,verify
class PagesCandidate(unittest.TestCase):
    def setUp(self):self.today=date(2027,1,1)
    def test_twelve_descending_and_no_market(self):
        files=render(self.today,{self.today:"PRIVATE_REPORT_COMMITTED"})
        x=json.loads(files["status.json"])
        self.assertEqual([r["day"] for r in x["days"]],[(self.today-timedelta(days=i)).isoformat() for i in range(12)])
        self.assertEqual(x["status"],"NO_MARKET_REPORT_PUBLISHED")
        self.assertNotIn("100.00",files["index.html"].decode())
        self.assertEqual(files["index.html"].decode().count("<details>"),11)
    def test_reject_untrusted_market_or_extra_keys(self):
        for x in ("<script>alert(1)</script>","EURUSD 1.23","BUY 95"):
            with self.assertRaises(ValueError):render(self.today,{self.today:x})
        with self.assertRaises(ValueError):render(self.today,{self.today-timedelta(days=12):"UNKNOWN"})
        with self.assertRaises(ValueError):render(self.today,{"2027-01-01":"UNKNOWN"})
    def test_demo_deterministic_bound_and_label(self):
        a=render(self.today,{self.today:"PRIVATE_REPORT_COMMITTED"},demo=True)
        self.assertEqual(a,render(self.today,{self.today:"PRIVATE_REPORT_COMMITTED"},demo=True))
        self.assertIn("虚构示例",a["index.html"].decode())
        self.assertLess(sum(map(len,a.values())),5000000)
        self.assertNotIn("https://",a["index.html"].decode())
    def test_output_extra_mutation_and_symlink_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp).resolve()/"gdt-public-daily-status"
            args=(self.today,{})
            build(p,*args)
            (p/"extra").write_text("private")
            with self.assertRaises(ValueError):verify(p,*args)
            (p/"extra").unlink()
            (p/"index.html").unlink()
            (p/"index.html").symlink_to(p/"status.json")
            with self.assertRaises(ValueError):verify(p,*args)
    def test_exact_preview(self):
        a=render(self.today,{self.today:"PRIVATE_REPORT_COMMITTED"},demo=True)
        for k,v in a.items():
            self.assertEqual(Path("deploy/public-pages-preview",k).read_bytes(),v)
if __name__=="__main__":unittest.main()
