import copy
import tempfile
import unittest
from pathlib import Path
import app

class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.old_db=app.DB
        app.DB=str(Path(self.temp.name)/'test.sqlite3');app.init()
    def tearDown(self):
        app.DB=self.old_db;self.temp.cleanup()
    def get(self,kind,entity_id):
        with app.connect() as c:
            row=next(r for r in app.source_history(c) if r['kind']==kind and r['entity_id']==entity_id)
        return {key:copy.deepcopy(row[key]) for key in ['marketplace','account','kind','external_id','revision','operation']}
    def apply(self,data):
        with app.connect() as c:
            c.execute('BEGIN IMMEDIATE');return app.import_operation(c,data)
    def test_duplicates_conflicting_revision_and_stale(self):
        sale=self.get('sales',1)
        self.assertEqual(self.apply(sale)['status'],'duplicate')
        sale['operation']['commission']=40000
        with self.assertRaises(ValueError):self.apply(sale)
        sale['revision']=2
        self.assertEqual(self.apply(sale)['status'],'updated')
        self.assertEqual(self.apply(sale)['status'],'duplicate')
        sale['revision']=1;sale['operation']['commission']=0
        self.assertEqual(self.apply(sale)['status'],'stale')
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM sales').fetchone()[0],3)
            self.assertEqual(app.report(c)['totals']['profit'],151000)
            source=next(s for s in app.source_history(c) if s['kind']=='sales' and s['entity_id']==1)
            self.assertEqual([v['revision'] for v in source['versions']],[2,1])
            self.assertEqual(source['versions'][1]['payload']['commission'],30000)
    def test_backdated_receipt_recalculates_both_markets(self):
        receipt=self.get('receipts',1);receipt['revision']=2;receipt['operation']['unit_cost']=70000
        self.apply(receipt)
        with app.connect() as c:
            r=app.report(c)
            self.assertEqual(r['sales'][0]['cogs'],170000)
            self.assertEqual(r['totals']['profit'],171000)
        receipt=self.get('receipts',2);receipt['revision']=2;receipt['operation']['unit_cost']=90000
        self.apply(receipt)
        with app.connect() as c:
            r=app.report(c)
            self.assertEqual([s['cogs'] for s in r['sales']],[160000,90000,120000])
            self.assertEqual(r['totals']['profit'],191000)
            self.assertEqual(sum(i['value'] for i in r['inventory']),270000)
    def test_invalid_correction_rolls_back_operation_and_history(self):
        receipt=self.get('receipts',1);receipt['revision']=2;receipt['operation']['date']='2026-12-10'
        self.apply(receipt) # партия 03.12 покрывает первые три продажи товара А
        receipt=self.get('receipts',2);before=copy.deepcopy(receipt);receipt['revision']=2;receipt['operation']['quantity']=1
        with self.assertRaises(ValueError):self.apply(receipt)
        self.assertEqual(self.get('receipts',2),before)
        sale=self.get('sales',1);sale['revision']=2;sale['operation']['date']='2026-11-01'
        with self.assertRaises(ValueError):self.apply(sale)
        self.assertEqual(self.get('sales',1)['revision'],1)
    def test_sale_correction_replays_later_fifo_and_returns(self):
        ret={'marketplace':'Ozon','kind':'returns','external_id':'R-1','revision':1,'operation':{'date':'2026-12-08','external_sale_id':'LOCAL-SALES-1','quantity':1}}
        self.apply(ret)
        sale=self.get('sales',1);sale['revision']=2;sale['operation']['unit_price']=160000;sale['operation']['quantity']=1
        self.apply(sale)
        with app.connect() as c:
            r=app.report(c)
            self.assertEqual(r['sales'][0]['cogs'],80000)
            self.assertEqual(r['returns'][0]['revenue'],-160000)
            self.assertEqual(r['returns'][0]['cogs'],-80000)
        ret['revision']=2;ret['operation']['quantity']=2
        with self.assertRaises(ValueError):self.apply(ret)
    def test_expense_and_return_updates_by_external_id(self):
        expense={'kind':'expenses','marketplace':'WB','external_id':'FEE-1','revision':1,'operation':{'date':'2026-12-09','external_product_id':'WB-DEMO-001','category':'logistics','amount':10000}}
        self.assertEqual(self.apply(expense)['status'],'created')
        expense['revision']=2;expense['operation']['amount']=20000;expense['operation']['date']='2026-12-06'
        self.apply(expense)
        ret={'kind':'returns','marketplace':'WB','external_id':'R-1','revision':1,'operation':{'date':'2026-12-10','external_sale_id':'LOCAL-SALES-2','quantity':1}}
        self.apply(ret);ret['revision']=2;ret['operation']['date']='2026-12-09';self.apply(ret)
        with app.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM expenses').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM returns').fetchone()[0],1)
            r=app.report(c,'2026-12-06','2026-12-06',market='WB')
            self.assertEqual(r['totals']['profit'],0)
            self.assertEqual(r['totals']['expenses'],50000)
    def test_keys_scope_and_migration_idempotence(self):
        for market in ['Ozon','WB']:
            for account in ['one','two']:
                self.apply({'kind':'expenses','marketplace':market,'account':account,'external_id':'SAME-ID','revision':1,'operation':{'date':'2026-12-08','external_product_id':market.upper()+'-DEMO-001','category':'other','amount':100}})
        with app.connect() as c:
            count=c.execute('SELECT count(*) FROM source_revisions').fetchone()[0]
            self.assertEqual(c.execute('SELECT count(*) FROM expenses').fetchone()[0],4)
        app.init();app.init()
        with app.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM source_revisions').fetchone()[0],count)
