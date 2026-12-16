import tempfile
import unittest
from pathlib import Path
import app

class OperationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.old_db=app.DB
        app.DB=str(Path(self.temp.name)/'test.sqlite3');app.init()
    def tearDown(self):
        app.DB=self.old_db;self.temp.cleanup()
    def add(self,kind,data):
        with app.connect() as c:
            c.execute('BEGIN IMMEDIATE');app.add_financial_operation(c,kind,data)
    def test_partial_returns_restore_original_lots(self):
        self.add('returns',dict(date='2026-12-08',sale_id=1,quantity=1))
        self.add('returns',dict(date='2026-12-09',sale_id=1,quantity=1))
        with app.connect() as c:
            r=app.report(c)
            self.assertEqual([-x['cogs'] for x in r['returns']],[80000,100000])
            self.assertEqual(r['totals']['revenue'],390000)
            self.assertEqual(r['totals']['cogs'],220000)
            self.assertEqual(r['totals']['expenses'],129000) # исходные комиссии не отменены
            self.assertEqual(r['totals']['profit'],41000)
            self.assertEqual(next(i for i in r['inventory'] if i['product_id']==1)['value'],280000)
    def test_return_period_and_market_filters(self):
        self.add('returns',dict(date='2026-12-08',sale_id=1,quantity=1))
        with app.connect() as c:
            r=app.report(c,'2026-12-08','2026-12-08',market='Ozon',product='1')
            self.assertEqual(r['totals']['profit'],-70000)
            self.assertEqual(r['totals']['revenue'],-150000)
            self.assertEqual(r['totals']['cogs'],-80000)
            self.assertEqual(len(r['sales']),0)
            self.assertEqual(len(r['returns']),1)
            self.assertEqual(app.report(c,'2026-12-08','2026-12-08',market='WB')['totals']['profit'],0)
            before=app.report(c,'2026-12-01','2026-12-07')
            self.assertEqual(before['totals']['profit'],161000)
            self.assertEqual(sum(i['value'] for i in before['inventory']),280000)
    def test_invalid_returns_rollback(self):
        for data in [dict(date='2026-12-04',sale_id=1,quantity=1),dict(date='2026-12-08',sale_id=1,quantity=3),dict(date='2026-12-08',sale_id=999,quantity=1)]:
            with self.assertRaises(ValueError): self.add('returns',data)
        self.add('returns',dict(date='2026-12-08',sale_id=1,quantity=2))
        with self.assertRaises(ValueError):self.add('returns',dict(date='2026-12-09',sale_id=1,quantity=1))
        with app.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM returns').fetchone()[0],1)
    def test_standalone_expense_and_filters(self):
        self.add('expenses',dict(date='2026-12-08',product_id=1,marketplace='WB',category='logistics',amount=12345,note='Возврат'))
        with app.connect() as c:
            r=app.report(c)
            self.assertEqual(r['totals']['profit'],161000-12345)
            self.assertEqual(r['totals']['logistics'],27000+12345)
            self.assertEqual(len(r['expenses']),10)
            r=app.report(c,'2026-12-08','2026-12-08',market='WB',product='1')
            self.assertEqual(r['totals']['profit'],-12345)
            self.assertEqual(r['totals']['quantity'],0)
            self.assertEqual(app.report(c,market='Ozon')['totals']['profit'],141000)
        with self.assertRaises(ValueError):self.add('expenses',dict(date='2026-12-08',product_id=1,marketplace='WB',category='other',amount=-1))
    def test_returned_stock_can_be_sold_again(self):
        self.add('returns',dict(date='2026-12-08',sale_id=1,quantity=2))
        with app.connect() as c:
            listing=c.execute("SELECT id FROM marketplace_listings WHERE product_id=1 AND marketplace='WB'").fetchone()[0]
            c.execute("INSERT INTO sales(date,product_id,marketplace,listing_id,quantity,unit_price) VALUES('2026-12-09',1,'WB',?,3,150000)",(listing,))
            entries,stock=app.ledger(c)
            self.assertEqual(entries[-1]['cogs'],280000)
            self.assertEqual(next(i for i in stock if i['product_id']==1)['quantity'],0)

