import sqlite3
import tempfile
import unittest
from pathlib import Path
import app

class ListingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.old_db=app.DB
        app.DB=str(Path(self.temp.name)/'test.sqlite3')
        app.init()
    def tearDown(self):
        app.DB=self.old_db
        self.temp.cleanup()
    def test_external_ids_share_product_and_fifo(self):
        with app.connect() as c:
            report=app.report(c)
            ozon,wb=[s for s in report['sales'] if s['product_id']==1]
            self.assertNotEqual(ozon['external_product_id'],wb['external_product_id'])
            self.assertEqual(ozon['product_id'],wb['product_id'])
            self.assertEqual(ozon['cogs']+wb['cogs'],280000)
            for s in [ozon,wb]:
                resolved=app.resolve_listing(c,{'listing_id':s['listing_id']})
                self.assertEqual(resolved['product_id'],1)
                self.assertEqual(resolved['marketplace'],s['marketplace'])
            self.assertEqual(report['totals']['profit'],161000)
    def test_unique_within_market_and_invalid_mapping(self):
        with app.connect() as c:
            app.add_listing(c,dict(product_id=1,marketplace='Ozon',external_product_id='123'))
            app.add_listing(c,dict(product_id=1,marketplace='WB',external_product_id='123'))
            with self.assertRaises(ValueError):
                app.add_listing(c,dict(product_id=2,marketplace='Ozon',external_product_id='123'))
            with self.assertRaises(ValueError): app.resolve_listing(c,{'listing_id':9999})
            listing=c.execute("SELECT id FROM marketplace_listings WHERE product_id=1 AND marketplace='Ozon'").fetchone()[0]
            with self.assertRaises(ValueError): app.resolve_listing(c,{'listing_id':listing,'product_id':2})
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("INSERT INTO sales(date,product_id,quantity,unit_price,marketplace,listing_id) VALUES('2026-12-08',2,1,100,'Ozon',?)",(listing,))
    def test_legacy_migration_is_idempotent(self):
        # Воспроизводим структуру и пользовательские данные до миграции.
        with app.connect() as c:
            c.execute('DROP TRIGGER sales_listing_insert')
            c.execute('DROP TRIGGER sales_listing_update')
            c.execute('DROP TRIGGER listing_identity_update')
            c.execute('DROP TABLE sales')
            c.execute('DROP TABLE marketplace_listings')
            c.execute("CREATE TABLE sales(id INTEGER PRIMARY KEY,date TEXT,product_id INTEGER,marketplace TEXT,quantity INTEGER,unit_price INTEGER,commission INTEGER,logistics INTEGER,advertising INTEGER)")
            c.execute("INSERT INTO sales VALUES(42,'2026-12-05',1,'WB',1,150000,0,0,0)")
        app.init(); app.init()
        with app.connect() as c:
            sales=app.report(c)['sales']
            self.assertEqual(len(sales),1)
            self.assertEqual(sales[0]['id'],42)
            self.assertEqual(sales[0]['external_product_id'],'WB-DEMO-001')
            self.assertEqual(c.execute('SELECT count(*) FROM marketplace_listings').fetchone()[0],4)
