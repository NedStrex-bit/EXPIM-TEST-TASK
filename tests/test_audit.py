import csv
import io
import tempfile
import unittest
from pathlib import Path
import app

class AuditRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.old_db=app.DB
        app.DB=str(Path(self.temp.name)/'test.sqlite3');app.init()
    def tearDown(self):
        app.DB=self.old_db;self.temp.cleanup()
    def test_strict_dates_for_every_write_path(self):
        with app.connect() as c:
            listing=c.execute("SELECT id FROM marketplace_listings WHERE product_id=1 AND marketplace='Ozon'").fetchone()[0]
            bodies={'receipts':dict(product_id=1,quantity=1,unit_cost=100),
                    'sales':dict(listing_id=listing,quantity=1,unit_price=150000),
                    'returns':dict(sale_id=1,quantity=1),
                    'expenses':dict(product_id=1,marketplace='Ozon',category='other',amount=100)}
            for kind,body in bodies.items():
                before=c.execute(f'SELECT count(*) FROM {kind}').fetchone()[0]
                for invalid in ['20261208','2026-W50-2','2026-02-30','08.12.2026',None]:
                    with self.subTest(kind=kind,date=invalid),self.assertRaises(ValueError):
                        app.add_operation(c,kind,dict(body,date=invalid))
                self.assertEqual(c.execute(f'SELECT count(*) FROM {kind}').fetchone()[0],before)
    def test_sql_reconciliation_matches_all_filter_combinations(self):
        with app.connect() as c:
            app.add_operation(c,'returns',dict(date='2026-12-08',sale_id=2,quantity=1))
            app.add_operation(c,'expenses',dict(date='2026-12-09',product_id=2,marketplace='WB',category='other',amount=12345))
            for start,end in [('2026-12-01','2026-12-31'),('2026-12-08','2026-12-09'),('2026-11-01','2026-11-30')]:
                for market in ['', 'Ozon','WB']:
                    for product in ['', '1','2']:
                        r=app.report(c,start,end,market,product)
                        for sql_key,total_key in [('revenue_kopecks','revenue'),('expenses_kopecks','expenses'),('sold_units','quantity')]:
                            self.assertEqual(sum(x[sql_key] for x in r['sql_reconciliation']),r['totals'][total_key])
    def test_zero_revenue_margin_and_report_filters(self):
        with app.connect() as c:
            app.add_operation(c,'returns',dict(date='2026-12-08',sale_id=2,quantity=1))
            r=app.report(c,market='WB')
            self.assertEqual(r['totals']['profit'],-30000)
            self.assertIsNone(r['totals']['margin'])
            for filters in [dict(start='20261201'),dict(start='2026-12-10',end='2026-12-01'),dict(market='invalid'),dict(product='a')]:
                with self.assertRaises(ValueError):app.report(c,**filters)
    def test_csv_filtered_totals_and_common_inventory(self):
        with app.connect() as c:
            r=app.report(c,'2026-12-01','2026-12-31',market='WB')
            payload=app.report_csv(r,'2026-12-01','2026-12-31')
            rows=list(csv.DictReader(io.StringIO(payload.decode('utf-8-sig')),delimiter=';'))
            total=next(row for row in rows if row['Вид операции']=='Итого за период')
            self.assertEqual(total['Выручка, ₽'],'1500,00')
            self.assertEqual(total['Прибыль, ₽'],'200,00')
            stocks=[row for row in rows if row['Вид операции']=='Остаток общего склада']
            self.assertEqual(sum(float(row['Стоимость остатка, ₽'].replace(',','.')) for row in stocks),2800)
            self.assertTrue(all(row['Площадка']=='Все площадки' for row in stocks))
            c.execute("UPDATE products SET name='=1+1' WHERE id=1")
            rows=list(csv.DictReader(io.StringIO(app.report_csv(app.report(c),'','9999-12-31').decode('utf-8-sig')),delimiter=';'))
            self.assertTrue(any(row['Товар']=="'=1+1" for row in rows))
    def test_history_is_not_in_regular_report(self):
        with app.connect() as c:
            self.assertNotIn('source_operations',app.report(c))
            sources=app.source_history(c,include_versions=False)
            self.assertTrue(sources)
            self.assertTrue(all('versions' not in s and s['version_count']==1 for s in sources))
            self.assertEqual(len(app.operation_versions(c,sources[0]['id'])),1)
    def test_fifo_return_arrival_order_after_queue_optimization(self):
        receipts=[dict(id=1,date='2026-12-01',product_id=1,quantity=1,unit_cost=100),dict(id=2,date='2026-12-03',product_id=1,quantity=1,unit_cost=200)]
        def sale(id,date):return dict(id=id,date=date,product_id=1,quantity=1,unit_price=300,commission=0,logistics=0,advertising=0,marketplace='Ozon')
        entries,stock=app.calculate(receipts,[sale(1,'2026-12-02'),sale(2,'2026-12-05')],returns=[dict(id=1,date='2026-12-04',sale_id=1,quantity=1)])
        self.assertEqual(entries[-1]['cogs'],200) # Более раннее поступление раньше возвращённого товара.
        self.assertEqual(stock[0]['value'],100)
