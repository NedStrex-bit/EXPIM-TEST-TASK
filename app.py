import json, sqlite3, os, csv, io, argparse, tempfile
from collections import deque
from datetime import date, datetime, timezone
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).parent
DB = os.environ.get('EXPIM_DB', str(ROOT / 'data.sqlite3'))
DEMO_MODE=False

class DatabaseConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try: return super().__exit__(*args)
        finally: self.close()

def connect():
    if os.environ.get('TURSO_DATABASE_URL'):
        from cloud_db import CloudConnection
        c=CloudConnection(os.environ['TURSO_DATABASE_URL'],os.environ.get('TURSO_AUTH_TOKEN',''))
        c.execute('PRAGMA foreign_keys=ON')
        return c
    c = sqlite3.connect(DB,factory=DatabaseConnection)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init():
    with connect() as c:
        c.executescript((ROOT / 'docs/schema.sql').read_text())
        if not c.execute('SELECT count(*) FROM products').fetchone()[0]:
            c.executemany('INSERT INTO products(id,name,sku) VALUES(?,?,?)', [(1,'Товар А','EXP-A-001'),(2,'Товар Б','EXP-B-002')])
            c.executemany('INSERT INTO receipts(date,product_id,quantity,unit_cost) VALUES(?,?,?,?)', [('2026-12-01',1,1,80000),('2026-12-03',1,3,100000),('2026-12-04',2,5,60000)])
            c.executemany('INSERT INTO sales(date,marketplace,product_id,quantity,unit_price,commission,logistics,advertising) VALUES(?,?,?,?,?,?,?,?)', [('2026-12-05','Ozon',1,2,150000,30000,10000,15000),('2026-12-06','WB',1,1,150000,15000,5000,10000),('2026-12-07','Ozon',2,2,120000,24000,12000,8000)])

        # Миграция существующей базы без удаления пользовательских операций.
        if 'listing_id' not in {r['name'] for r in c.execute('PRAGMA table_info(sales)')}:
            c.execute('ALTER TABLE sales ADD COLUMN listing_id INTEGER REFERENCES marketplace_listings(id)')
        for product in c.execute('SELECT id FROM products').fetchall():
            for market in ['Ozon','WB']:
                c.execute('INSERT OR IGNORE INTO marketplace_listings(product_id,marketplace,external_product_id) VALUES(?,?,?)',
                          (product['id'],market,f"{market.upper()}-DEMO-{product['id']:03d}"))
        c.execute("""UPDATE sales SET listing_id=(SELECT id FROM marketplace_listings l
                    WHERE l.product_id=sales.product_id AND l.marketplace=sales.marketplace ORDER BY id LIMIT 1)
                    WHERE listing_id IS NULL""")
        c.executescript("""
        CREATE TRIGGER IF NOT EXISTS sales_listing_insert BEFORE INSERT ON sales
        WHEN NEW.listing_id IS NULL OR NOT EXISTS (
            SELECT 1 FROM marketplace_listings WHERE id=NEW.listing_id
            AND product_id=NEW.product_id AND marketplace=NEW.marketplace)
        BEGIN SELECT RAISE(ABORT,'Карточка площадки не соответствует товару или площадке'); END;
        CREATE TRIGGER IF NOT EXISTS sales_listing_update BEFORE UPDATE ON sales
        WHEN NEW.listing_id IS NULL OR NOT EXISTS (
            SELECT 1 FROM marketplace_listings WHERE id=NEW.listing_id
            AND product_id=NEW.product_id AND marketplace=NEW.marketplace)
        BEGIN SELECT RAISE(ABORT,'Карточка площадки не соответствует товару или площадке'); END;
        CREATE TRIGGER IF NOT EXISTS listing_identity_update BEFORE UPDATE ON marketplace_listings
        WHEN EXISTS(SELECT 1 FROM sales WHERE listing_id=OLD.id)
        AND (NEW.product_id!=OLD.product_id OR NEW.marketplace!=OLD.marketplace OR NEW.external_product_id!=OLD.external_product_id)
        BEGIN SELECT RAISE(ABORT,'Нельзя изменить карточку с продажами'); END;
        """)

        for kind in ['receipts','sales','returns','expenses']:
            for row in c.execute(f'SELECT * FROM {kind}').fetchall():
                register_local(c,kind,row['id'])

def add_listing(c,data):
    external=data.get('external_product_id')
    if not isinstance(external,str) or not 1 <= len(external.strip()) <= 100:
        raise ValueError('Укажите ID площадки длиной от 1 до 100 символов')
    if data.get('marketplace') not in ['Ozon','WB']:
        raise ValueError('Неизвестная площадка')
    if type(data.get('product_id')) is not int:
        raise ValueError('Некорректный товар')
    try:
        c.execute('INSERT INTO marketplace_listings(product_id,marketplace,external_product_id) VALUES(?,?,?)',
                  (data['product_id'],data['marketplace'],external.strip()))
    except sqlite3.IntegrityError as e:
        if 'UNIQUE' in str(e): raise ValueError('Этот ID уже привязан к товару на выбранной площадке') from e
        raise ValueError('Неизвестный товар') from e

def resolve_listing(c,data):
    if type(data.get('listing_id')) is not int:
        raise ValueError('Выберите карточку товара на площадке')
    listing=c.execute('SELECT * FROM marketplace_listings WHERE id=?',(data['listing_id'],)).fetchone()
    if listing is None: raise ValueError('Карточка площадки не найдена')
    for key in ['product_id','marketplace']:
        if key in data and data[key] != listing[key]:
            raise ValueError('Карточка площадки не соответствует товару или площадке')
        data[key]=listing[key]
    return data

def calculate(receipts, sales, end='9999-12-31', returns=None):
    lots = {}; calculated = []; sold = {}; returned = {}
    events = [(r['date'],0,r['id'],r) for r in receipts if r['date'] <= end]
    events += [(s['date'],1,s['id'],s) for s in sales if s['date'] <= end]
    events += [(r['date'],2,r['id'],r) for r in (returns or []) if r['date'] <= end]
    for _, kind, _, row in sorted(events):
        if kind == 2:
            original = sold.get(row['sale_id'])
            if original is None:
                raise ValueError('Возврат не может быть раньше исходной продажи')
            used = returned.setdefault(row['sale_id'],[0]*len(original['allocations']))
            if sum(used)+row['quantity'] > original['quantity']:
                raise ValueError('Количество возвратов превышает количество исходной продажи')
            needed=row['quantity']; allocations=[]; cost=0
            for i, allocation in enumerate(original['allocations']):
                if not needed: break
                qty=min(needed,allocation['quantity']-used[i])
                if qty:
                    used[i]+=qty; needed-=qty
                    part=dict(allocation,quantity=qty,cost=qty*allocation['unit_cost'])
                    allocations.append(part); cost+=part['cost']
                    lots.setdefault(original['product_id'],deque()).append({
                        'id':allocation['receipt_id'],'date':row['date'],
                        'product_id':original['product_id'],'quantity':qty,'remaining':qty,
                        'unit_cost':allocation['unit_cost'],'return_id':row['id']})
            revenue=-row['quantity']*original['unit_price']
            calculated.append(dict(row,type='return',product_id=original['product_id'],
                marketplace=original['marketplace'],external_product_id=original.get('external_product_id',''),
                quantity=-row['quantity'],revenue=revenue,cogs=-cost,expenses=0,
                commission=0,logistics=0,advertising=0,other=0,profit=revenue+cost,allocations=allocations))
            continue
        p = row['product_id']
        if kind == 0:
            lots.setdefault(p,deque()).append(dict(row,remaining=row['quantity']))
            continue
        needed = row['quantity']; allocations = []; cost = 0
        active=lots.get(p,deque())
        while needed and active:
            lot=active[0]
            qty = min(needed,lot['remaining'])
            if qty:
                allocations.append({'receipt_id':lot['id'],'date':lot['date'],'quantity':qty,
                    'unit_cost':lot['unit_cost'],'cost':qty*lot['unit_cost'],'return_id':lot.get('return_id')})
                lot['remaining'] -= qty; needed -= qty; cost += qty*lot['unit_cost']
            if not lot['remaining']: active.popleft()
        if needed:
            raise ValueError(f"Недостаточно товара для продажи от {row['date']}: товар #{p}, не хватает {needed} шт.")
        revenue = row['quantity']*row['unit_price']
        expenses = row['commission']+row['logistics']+row['advertising']
        entry=dict(row,type='sale',cogs=cost,revenue=revenue,expenses=expenses,other=0,profit=revenue-cost-expenses,allocations=allocations)
        calculated.append(entry); sold[row['id']]=entry
    inventory = [{'product_id':p,'quantity':sum(l['remaining'] for l in ls),'value':sum(l['remaining']*l['unit_cost'] for l in ls),'lots':[l for l in ls if l['remaining']]} for p,ls in lots.items()]
    return calculated,inventory

def ledger(c,end='9999-12-31'):
    return calculate([dict(r) for r in c.execute('SELECT * FROM receipts')],
        [dict(r) for r in c.execute('SELECT s.*, l.external_product_id FROM sales s JOIN marketplace_listings l ON l.id=s.listing_id')],
        end,[dict(r) for r in c.execute('SELECT * FROM returns')])

def validate_date(value):
    if not isinstance(value,str): raise ValueError('Дата должна быть в формате ГГГГ-ММ-ДД')
    try: parsed=date.fromisoformat(value)
    except ValueError: raise ValueError('Укажите существующую дату в формате ГГГГ-ММ-ДД') from None
    if parsed.isoformat()!=value: raise ValueError('Дата должна быть в формате ГГГГ-ММ-ДД')
    return value

def add_operation(c,kind,data):
    normalized=validate_operation(c,kind,data)
    fields=list(normalized)
    entity_id=c.execute(f"INSERT INTO {kind}({','.join(fields)}) VALUES({','.join('?' for _ in fields)})",list(normalized.values())).lastrowid
    ledger(c)
    return entity_id

def add_financial_operation(c,kind,data):
    return add_operation(c,kind,data)

def validate_operation(c,kind,data):
    data=dict(data)
    validate_date(data.get('date'))
    if kind=='sales': resolve_listing(c,data)
    fields={
        'receipts':['date','product_id','quantity','unit_cost'],
        'sales':['date','product_id','quantity','marketplace','listing_id','unit_price','commission','logistics','advertising'],
        'returns':['date','sale_id','quantity'],
        'expenses':['date','product_id','marketplace','category','amount','note'],
    }[kind]
    if kind=='sales':
        for k in ['commission','logistics','advertising']: data.setdefault(k,0)
    if kind=='expenses':
        data.setdefault('note','')
        if data.get('category') not in ['commission','logistics','advertising','other']: raise ValueError('Неизвестный вид расхода')
        if not isinstance(data['note'],str) or len(data['note'])>300: raise ValueError('Комментарий — не более 300 символов')
    for key in fields:
        if key in ['date','marketplace','category','note']: continue
        minimum=0 if key in ['commission','logistics','advertising'] else 1
        if type(data.get(key)) is not int or not minimum <= data[key] <= 10**10:
            raise ValueError(f'Некорректное значение: {key}')
    if 'marketplace' in fields and data.get('marketplace') not in ['Ozon','WB']: raise ValueError('Неизвестная площадка')
    if kind=='returns' and not c.execute('SELECT id FROM sales WHERE id=?',(data['sale_id'],)).fetchone():
        raise ValueError('Исходная продажа не найдена')
    return {k:data[k] for k in fields}

def source_payload(c,kind,entity):
    d=dict(entity)
    d.pop('id',None)
    if kind in ['sales','expenses']:
        if kind=='sales':
            listing=c.execute('SELECT external_product_id FROM marketplace_listings WHERE id=?',(d.pop('listing_id'),)).fetchone()
        else:
            listing=c.execute('SELECT external_product_id FROM marketplace_listings WHERE product_id=? AND marketplace=? ORDER BY id LIMIT 1',(d['product_id'],d['marketplace'])).fetchone()
        if listing is None: raise ValueError('Нет карточки для товара расхода')
        d['external_product_id']=listing['external_product_id'];d.pop('product_id');d.pop('marketplace')
    elif kind=='returns':
        source=c.execute("SELECT external_id FROM source_operations WHERE kind='sales' AND entity_id=?",(d.pop('sale_id'),)).fetchone()
        d['external_sale_id']=source['external_id']
    return d

def register_local(c,kind,entity_id):
    if c.execute('SELECT id FROM source_operations WHERE kind=? AND entity_id=?',(kind,entity_id)).fetchone(): return
    entity=c.execute(f'SELECT * FROM {kind} WHERE id=?',(entity_id,)).fetchone()
    account='demo'
    if kind=='receipts': market='internal'
    elif kind=='returns':
        original=c.execute("SELECT marketplace,account FROM source_operations WHERE kind='sales' AND entity_id=?",(entity['sale_id'],)).fetchone()
        market=original['marketplace'];account=original['account']
    else: market=entity['marketplace']
    payload=json.dumps(source_payload(c,kind,entity),sort_keys=True,ensure_ascii=False,separators=(',',':'))
    now=datetime.now(timezone.utc).isoformat(timespec='microseconds')
    external=f"LOCAL-{kind.upper()}-{entity_id}"
    # Внешний импорт может использовать такое же имя; локальная запись получает свободный ID.
    while c.execute('SELECT id FROM source_operations WHERE marketplace=? AND account=? AND kind=? AND external_id=?',(market,account,kind,external)).fetchone(): external+='-local'
    cur=c.execute('INSERT INTO source_operations(marketplace,account,kind,external_id,entity_id,revision,payload,updated_at) VALUES(?,?,?,?,?,1,?,?)',(market,account,kind,external,entity_id,payload,now))
    c.execute('INSERT INTO source_revisions(source_operation_id,revision,payload,received_at) VALUES(?,1,?,?)',(cur.lastrowid,payload,now))

def import_operation(c,envelope):
    kind=envelope.get('kind');market=envelope.get('marketplace');account=envelope.get('account','demo')
    external=envelope.get('external_id');revision=envelope.get('revision');payload=envelope.get('operation')
    if kind not in ['receipts','sales','returns','expenses']: raise ValueError('Неизвестный тип операции')
    if market not in (['internal'] if kind=='receipts' else ['Ozon','WB']): raise ValueError('Неверный источник операции')
    for label,value in [('ID операции',external),('Кабинет',account)]:
        if not isinstance(value,str) or not 1<=len(value.strip())<=100: raise ValueError(f'{label}: от 1 до 100 символов')
    external=external.strip();account=account.strip()
    if type(revision) is not int or not 1<=revision<=10**10: raise ValueError('Версия должна быть положительным целым числом')
    if not isinstance(payload,dict): raise ValueError('Не указаны данные операции')
    existing=c.execute('SELECT * FROM source_operations WHERE marketplace=? AND account=? AND kind=? AND external_id=?',(market,account,kind,external)).fetchone()
    if existing and revision<existing['revision']:
        return {'status':'stale','revision':existing['revision'],'entity_id':existing['entity_id']}
    data=dict(payload)
    if kind in ['sales','expenses']:
        if not isinstance(data.get('external_product_id'),str) or not data['external_product_id'].strip(): raise ValueError('Укажите внешний ID товара')
        listing=c.execute('SELECT * FROM marketplace_listings WHERE marketplace=? AND external_product_id=?',(market,data.get('external_product_id'))).fetchone()
        if not listing: raise ValueError('Неизвестный ID товара: сначала добавьте карточку площадки')
        data['product_id']=listing['product_id'];data['marketplace']=market
        if kind=='sales': data['listing_id']=listing['id']
    elif kind=='returns':
        if not isinstance(data.get('external_sale_id'),str) or not data['external_sale_id'].strip(): raise ValueError('Укажите внешний ID исходной продажи')
        original=c.execute("SELECT entity_id FROM source_operations WHERE marketplace=? AND account=? AND kind='sales' AND external_id=?",(market,account,data.get('external_sale_id'))).fetchone()
        if not original: raise ValueError('Не найдена исходная продажа по внешнему ID в этом кабинете')
        data['sale_id']=original['entity_id']
    normalized=validate_operation(c,kind,data)
    # Канонизируем разрешённые поля, чтобы порядок ключей не создавал ложную корректировку.
    canonical=dict(normalized)
    if kind in ['sales','expenses']:
        canonical['external_product_id']=payload['external_product_id'];canonical.pop('product_id');canonical.pop('marketplace')
        canonical.pop('listing_id',None)
    elif kind=='returns': canonical['external_sale_id']=payload['external_sale_id'];canonical.pop('sale_id')
    serialized=json.dumps(canonical,sort_keys=True,ensure_ascii=False,separators=(',',':'))
    if existing and revision==existing['revision']:
        if serialized!=existing['payload']: raise ValueError('Эта версия уже загружена с другими данными. Укажите следующую версию')
        return {'status':'duplicate','revision':revision,'entity_id':existing['entity_id']}
    fields=list(normalized)
    if existing:
        entity_id=existing['entity_id']
        c.execute(f"UPDATE {kind} SET {','.join(k+'=?' for k in fields)} WHERE id=?",[*normalized.values(),entity_id])
    else:
        entity_id=c.execute(f"INSERT INTO {kind}({','.join(fields)}) VALUES({','.join('?' for _ in fields)})",list(normalized.values())).lastrowid
    ledger(c)  # Полный пересчёт, включая последующие продажи и возвраты; ошибка откатывает всё.
    now=datetime.now(timezone.utc).isoformat(timespec='microseconds')
    if existing:
        source_id=existing['id']
        c.execute('UPDATE source_operations SET revision=?,payload=?,updated_at=? WHERE id=?',(revision,serialized,now,source_id))
    else:
        source_id=c.execute('INSERT INTO source_operations(marketplace,account,kind,external_id,entity_id,revision,payload,updated_at) VALUES(?,?,?,?,?,?,?,?)',(market,account,kind,external,entity_id,revision,serialized,now)).lastrowid
    c.execute('INSERT INTO source_revisions(source_operation_id,revision,payload,received_at) VALUES(?,?,?,?)',(source_id,revision,serialized,now))
    return {'status':'updated' if existing else 'created','revision':revision,'entity_id':entity_id}

def operation_versions(c,source_id):
    return [dict(r,payload=json.loads(r['payload'])) for r in c.execute(
        'SELECT * FROM source_revisions WHERE source_operation_id=? ORDER BY revision DESC',(source_id,))]

def source_history(c,include_versions=True):
    rows=c.execute("""SELECT s.*, (SELECT count(*) FROM source_revisions r WHERE r.source_operation_id=s.id) AS version_count
                    FROM source_operations s ORDER BY updated_at DESC,id DESC""").fetchall()
    result=[]
    for r in rows:
        item=dict(r,operation=json.loads(r['payload']));item.pop('payload')
        if include_versions: item['versions']=operation_versions(c,r['id'])
        result.append(item)
    return result

def validate_filters(start='',end='9999-12-31',market='',product=''):
    if start: validate_date(start)
    validate_date(end)
    if start>end: raise ValueError('Начало периода не может быть позднее окончания')
    if market not in ['', 'Ozon','WB']: raise ValueError('Неизвестная площадка')
    if product and (not isinstance(product,str) or not product.isascii() or not product.isdigit() or int(product)<1):
        raise ValueError('Некорректный фильтр товара')

def report(c,start='',end='9999-12-31',market='',product=''):
    validate_filters(start,end,market,product)
    computed, inventory = ledger(c,end)
    def matches(r):
        return start <= r['date'] <= end and (not market or r['marketplace']==market) and (not product or str(r['product_id'])==product)
    selected=[s for s in computed if matches(s)]
    extra=[dict(r) for r in c.execute('SELECT * FROM expenses') if matches(r)]
    expense_entries=[]
    for e in extra:
        entry=dict(e,type='expense',quantity=0,revenue=0,cogs=0,expenses=e['amount'],profit=-e['amount'],commission=0,logistics=0,advertising=0,other=0)
        entry[e['category']]=e['amount']; expense_entries.append(entry)
    entries=selected+expense_entries
    totals = {k:sum(s[k] for s in entries) for k in ['revenue','cogs','expenses','profit','commission','logistics','advertising','other','quantity']}
    totals['margin'] = totals['profit']/totals['revenue']*100 if totals['revenue'] else None
    totals['returned_quantity']=-sum(s['quantity'] for s in selected if s['type']=='return')
    expense_rows=[dict(e,source='Отдельный расход') for e in extra]
    for sale in selected:
        if sale['type']!='sale': continue
        for category in ['commission','logistics','advertising']:
            if sale[category]: expense_rows.append(dict(id=sale['id'],date=sale['date'],product_id=sale['product_id'],marketplace=sale['marketplace'],category=category,amount=sale[category],note='',source=f"Продажа #{sale['id']}"))
    returned={}
    for r in computed:
        if r['type']=='return': returned[r['sale_id']]=returned.get(r['sale_id'],0)-r['quantity']
    return {'mode':'hosted' if os.environ.get('TURSO_DATABASE_URL') else ('demo' if DEMO_MODE else 'local'),'listings':[dict(r) for r in c.execute('SELECT * FROM marketplace_listings ORDER BY product_id,marketplace,id')],
        'products':[dict(p) for p in c.execute('SELECT * FROM products')],
        'sales':[s for s in selected if s['type']=='sale'],
        'returns':[s for s in selected if s['type']=='return'],
        'expenses':sorted(expense_rows,key=lambda e:(e['date'],e['id'])), 'entries':entries,
        'sale_options':[dict(s,returnable_quantity=s['quantity']-returned.get(s['id'],0)) for s in computed if s['type']=='sale'],
        'receipts':[dict(r) for r in c.execute('SELECT * FROM receipts') if start <= r['date'] <= end and (not product or str(r['product_id'])==product)],
        'inventory':[r for r in inventory if not product or str(r['product_id'])==product],
        'totals':totals,'sql_reconciliation':[dict(r) for r in c.execute((ROOT/'docs/report.sql').read_text(),{'start':start,'end':end,'market':market,'product':product})]}

def report_csv(data,start,end):
    out=io.StringIO(newline='');writer=csv.writer(out,delimiter=';')
    writer.writerow(['Период с','Период по','Вид операции','ID','Дата','Товар','Площадка','Количество, шт.',
                     'Выручка, ₽','Себестоимость FIFO, ₽','Расходы, ₽','Прибыль, ₽','Маржа, %','Стоимость остатка, ₽','Комментарий'])
    names={p['id']:p['name'] for p in data['products']}
    labels={'sale':'Продажа','return':'Возврат','expense':'Расход'}
    def cash(n):
        return ('-' if n<0 else '')+str(abs(n)//100)+','+f'{abs(n)%100:02d}'
    def safe(text):
        text=str(text)
        return "'"+text if text.startswith(('=','+','-','@','\t','\r','\n')) else text
    for e in sorted(data['entries'],key=lambda x:(x['date'],x['type'],x['id'])):
        writer.writerow([start,end,labels[e['type']],e['id'],e['date'],safe(names[e['product_id']]),e['marketplace'],e['quantity'],
                         cash(e['revenue']),cash(e['cogs']),cash(e['expenses']),cash(e['profit']),
                         '' if not e['revenue'] else f"{e['profit']/e['revenue']*100:.2f}".replace('.',','),'',safe(e.get('note',''))])
    t=data['totals']
    writer.writerow([start,end,'Итого за период','','','','',t['quantity'],cash(t['revenue']),cash(t['cogs']),cash(t['expenses']),cash(t['profit']),
                     '' if t['margin'] is None else f"{t['margin']:.2f}".replace('.',','),'',''])
    for stock in data['inventory']:
        writer.writerow([start,end,'Остаток общего склада','',end,safe(names[stock['product_id']]),'Все площадки',stock['quantity'],
                         '','','','','',cash(stock['value']),'На конец периода; фильтр площадки не применяется'])
    return out.getvalue().encode('utf-8-sig')

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT/'static'),**kwargs)
    def respond(self,status,data):
        body = json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        parsed = urlparse(self.path);q=parse_qs(parsed.query)
        try:
            if parsed.path in ['/api/report','/api/export']:
                filters={k:q[k][0] for k in ['start','end','market','product'] if k in q}
                with connect() as c:
                    c.execute('BEGIN')
                    result=report(c,**filters)
                if parsed.path=='/api/report': return self.respond(200,result)
                body=report_csv(result,filters.get('start',''),filters.get('end','9999-12-31'))
                self.send_response(200)
                self.send_header('Content-Type','text/csv; charset=utf-8')
                self.send_header('Content-Disposition','attachment; filename="expim-report.csv"')
                self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            elif parsed.path=='/api/sources':
                with connect() as c:
                    c.execute('BEGIN');result=source_history(c,include_versions=False)
                self.respond(200,{'operations':result})
            elif parsed.path=='/api/history':
                raw=q.get('source_id',[''])[0]
                if not raw.isascii() or not raw.isdigit() or int(raw)<1: raise ValueError('Укажите ID операции')
                with connect() as c:
                    c.execute('BEGIN')
                    if not c.execute('SELECT id FROM source_operations WHERE id=?',(int(raw),)).fetchone():
                        return self.respond(404,{'error':'Операция не найдена'})
                    result=operation_versions(c,int(raw))
                self.respond(200,{'versions':result})
            else: super().do_GET()
        except (ValueError,TypeError) as e: self.respond(400,{'error':str(e)})
    def do_POST(self):
        try:
            if self.path not in ['/api/receipts','/api/sales','/api/listings','/api/returns','/api/expenses','/api/import']: return self.respond(404,{'error':'Не найдено'})
            length=int(self.headers.get('Content-Length','0'))
            if length>10000: raise ValueError('Слишком большой запрос')
            data=json.loads(self.rfile.read(length)); kind=self.path.split('/')[-1]
            if not isinstance(data,dict): raise ValueError('Ожидается объект операции')
            if kind=='import':
                with connect() as c:
                    c.execute('BEGIN IMMEDIATE')
                    result=import_operation(c,data)
                return self.respond(200,result)
            if kind=='listings':
                with connect() as c: add_listing(c,data)
                return self.respond(201,{'ok':True})
            with connect() as c:
                c.execute('BEGIN IMMEDIATE')
                entity_id=add_operation(c,kind,data)
                register_local(c,kind,entity_id)
            self.respond(201,{'ok':True})
        except (ValueError,KeyError,sqlite3.IntegrityError,TypeError) as e: self.respond(400,{'error':str(e)})

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='EXPIM: локальная управленческая аналитика')
    parser.add_argument('--demo',action='store_true',help='Чистая отдельная демобаза при каждом запуске')
    parser.add_argument('--port',type=int,help='Локальный порт (по умолчанию 8000, в деморежиме 8001)')
    args=parser.parse_args()
    DEMO_MODE=args.demo
    if args.demo:
        DB=str(Path(tempfile.mkdtemp(prefix='expim-demo-'))/'data.sqlite3')
        print(f'Чистая демобаза: {DB}. Основная база не изменяется.',flush=True)
    init(); port=args.port or int(os.environ.get('PORT','8001' if args.demo else '8000'))
    print(f'EXPIM: http://127.0.0.1:{port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
