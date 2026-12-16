import unittest
from app import calculate

def receipt(id,date,qty,cost): return dict(id=id,date=date,product_id=1,quantity=qty,unit_cost=cost)
def sale(id,date,qty): return dict(id=id,date=date,product_id=1,quantity=qty,unit_price=150000,commission=30000,logistics=10000,advertising=15000)

class BusinessTests(unittest.TestCase):
    def test_fifo_across_lots_and_expenses(self):
        sales,stock=calculate([receipt(1,'2026-12-01',1,80000),receipt(2,'2026-12-03',3,100000)],[sale(1,'2026-12-05',2)])
        self.assertEqual(sales[0]['cogs'],180000)
        self.assertEqual(sales[0]['profit'],65000)
        self.assertEqual(stock[0]['value'],200000)
        self.assertEqual([x['quantity'] for x in sales[0]['allocations']],[1,1])
    def test_backdated_receipt_replays_and_as_of_stock(self):
        receipts=[receipt(1,'2026-12-03',3,100000),receipt(2,'2026-12-01',1,80000),receipt(3,'2026-12-10',10,50000)]
        sales,stock=calculate(receipts,[sale(1,'2026-12-05',2),sale(2,'2026-12-06',1)],'2026-12-05')
        self.assertEqual(len(sales),1)
        self.assertEqual(sales[0]['cogs'],180000)
        self.assertEqual(stock[0]['quantity'],2)
        all_sales,_=calculate(receipts,[sale(1,'2026-12-05',2),sale(2,'2026-12-06',1)])
        self.assertEqual(all_sales[1]['cogs'],100000)
    def test_negative_stock_and_future_receipt_rejected(self):
        with self.assertRaises(ValueError):
            calculate([receipt(1,'2026-12-06',5,80000)],[sale(1,'2026-12-05',1)])
        with self.assertRaises(ValueError):
            calculate([receipt(1,'2026-12-01',1,80000)],[sale(1,'2026-12-05',2)])

if __name__=='__main__': unittest.main()
