-- Сверка выручки за вычетом возвратов и расходов с теми же фильтрами, что в отчёте.
-- FIFO и прибыль рассчитывает app.calculate по полной хронологии до конца периода.
WITH operations AS (
 SELECT date,product_id,marketplace,quantity*unit_price AS revenue,
        commission+logistics+advertising AS expenses,quantity AS units FROM sales
 UNION ALL
 SELECT r.date,s.product_id,s.marketplace,-r.quantity*s.unit_price,0,-r.quantity
 FROM returns r JOIN sales s ON s.id=r.sale_id
 UNION ALL
 SELECT date,product_id,marketplace,0,amount,0 FROM expenses
)
SELECT marketplace,SUM(revenue) AS revenue_kopecks,
 SUM(expenses) AS expenses_kopecks,SUM(units) AS sold_units
FROM operations
WHERE date BETWEEN :start AND :end
 AND (:market='' OR marketplace=:market)
 AND (:product='' OR product_id=CAST(:product AS INTEGER))
GROUP BY marketplace;
