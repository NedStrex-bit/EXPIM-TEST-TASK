-- Реализованное ядро прототипа. Денежные значения в копейках.
CREATE TABLE IF NOT EXISTS products (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, sku TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS receipts (
 id INTEGER PRIMARY KEY, date TEXT NOT NULL, product_id INTEGER NOT NULL REFERENCES products(id),
 quantity INTEGER NOT NULL CHECK(quantity>0), unit_cost INTEGER NOT NULL CHECK(unit_cost>0)
);
CREATE TABLE IF NOT EXISTS marketplace_listings (
 id INTEGER PRIMARY KEY,
 product_id INTEGER NOT NULL REFERENCES products(id),
 marketplace TEXT NOT NULL CHECK(marketplace IN ('Ozon','WB')),
 external_product_id TEXT NOT NULL CHECK(length(trim(external_product_id)) BETWEEN 1 AND 100),
 UNIQUE(marketplace, external_product_id),
 UNIQUE(id,product_id,marketplace)
);
CREATE TABLE IF NOT EXISTS sales (
 id INTEGER PRIMARY KEY, date TEXT NOT NULL, product_id INTEGER NOT NULL REFERENCES products(id),
 marketplace TEXT NOT NULL CHECK(marketplace IN ('Ozon','WB')),
 listing_id INTEGER REFERENCES marketplace_listings(id),
 quantity INTEGER NOT NULL CHECK(quantity>0), unit_price INTEGER NOT NULL CHECK(unit_price>0),
 commission INTEGER NOT NULL DEFAULT 0 CHECK(commission>=0),
 logistics INTEGER NOT NULL DEFAULT 0 CHECK(logistics>=0), advertising INTEGER NOT NULL DEFAULT 0 CHECK(advertising>=0)
);
CREATE INDEX IF NOT EXISTS receipts_fifo ON receipts(product_id,date,id);
CREATE INDEX IF NOT EXISTS sales_period ON sales(date,product_id,marketplace);
CREATE TABLE IF NOT EXISTS returns (
 id INTEGER PRIMARY KEY, date TEXT NOT NULL,
 sale_id INTEGER NOT NULL REFERENCES sales(id),
 quantity INTEGER NOT NULL CHECK(quantity>0)
);
CREATE INDEX IF NOT EXISTS returns_sale ON returns(sale_id,date,id);
CREATE TABLE IF NOT EXISTS expenses (
 id INTEGER PRIMARY KEY, date TEXT NOT NULL,
 product_id INTEGER NOT NULL REFERENCES products(id),
 marketplace TEXT NOT NULL CHECK(marketplace IN ('Ozon','WB')),
 category TEXT NOT NULL CHECK(category IN ('commission','logistics','advertising','other')),
 amount INTEGER NOT NULL CHECK(amount>0),
 note TEXT NOT NULL DEFAULT '' CHECK(length(note)<=300)
);
CREATE INDEX IF NOT EXISTS expenses_period ON expenses(date,product_id,marketplace);
-- Устойчивая идентичность операции источника отдельно от товарного ID.
CREATE TABLE IF NOT EXISTS source_operations (
 id INTEGER PRIMARY KEY,
 marketplace TEXT NOT NULL CHECK(marketplace IN ('Ozon','WB','internal')),
 account TEXT NOT NULL DEFAULT 'demo',
 kind TEXT NOT NULL CHECK(kind IN ('receipts','sales','returns','expenses')),
 external_id TEXT NOT NULL,
 entity_id INTEGER NOT NULL,
 revision INTEGER NOT NULL CHECK(revision>0),
 payload TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 UNIQUE(marketplace,account,kind,external_id),
 UNIQUE(kind,entity_id)
);
CREATE TABLE IF NOT EXISTS source_revisions (
 id INTEGER PRIMARY KEY,
 source_operation_id INTEGER NOT NULL REFERENCES source_operations(id),
 revision INTEGER NOT NULL CHECK(revision>0),
 payload TEXT NOT NULL,
 received_at TEXT NOT NULL,
 UNIQUE(source_operation_id,revision)
);
