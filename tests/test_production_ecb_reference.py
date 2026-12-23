import unittest,tempfile,sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime,date,timezone
from decimal import Decimal
from src.production.data.ecb_reference import observations,save

class ECBReferenceTests(unittest.TestCase):
    def test_reference_cross_asof_no_ohlc(self):
        xml=b'<Envelope><Cube><Cube time="2026-12-22"><Cube currency="USD" rate="1"/><Cube currency="JPY" rate="150"/></Cube><Cube time="2026-12-21"><Cube currency="USD" rate="1.1"/><Cube currency="JPY" rate="165"/></Cube></Cube></Envelope>'
        asof=datetime(2026,12,22,10,tzinfo=timezone.utc)
        rows=observations(xml,asof,date(2015,1,1))
        self.assertEqual(len(rows),2)
        self.assertEqual({r[0] for r in rows},{"2026-12-21"})
        self.assertEqual(Decimal(rows[1][3]),Decimal("150"))
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"ecb.sqlite";sid=save(p,rows,asof,"source_hash")
            with closing(sqlite3.connect(p)) as db, db:
                self.assertEqual(db.execute("select count(*) from ecb_reference_observations where snapshot_id=?",(sid,)).fetchone()[0],2)
                self.assertFalse(db.execute("select name from sqlite_master where name in ('bars','approved_bars')").fetchall())
