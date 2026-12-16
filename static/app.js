const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=s=>document.querySelector(s);let data,view='overview',syncEdit=null,syncNotice='',reportLoading=false,loadSequence=0,loadController=null,appliedParams='';
const money=n=>new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(n/100)+' ₽';
const pct=n=>n===null?'—':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(n)+'%';
const margin=(profit,revenue)=>revenue===0?null:profit/revenue*100;
const dt=s=>s.split('-').reverse().join('.');
const name=id=>data.products.find(p=>p.id===id)?.name||'';
const badge=m=>`<span class="badge ${m==='Ozon'?'ozon':''}">${m==='WB'?'Wildberries':m}</span>`;
const profit=n=>`<span class="${n<0?'negative':'positive'}">${money(n)}</span>`;
const table=(heads,rows)=>`<div class="table-wrap"><table><thead><tr>${heads.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table>${rows.length?'':'<div class="empty">За выбранный период операций нет</div>'}</div>`;
const panel=(title,sub,body,extra='')=>`<section class="panel table-panel"><div class="panel-head"><div><h2>${title}</h2><small>${sub}</small></div>${extra}</div>${body}</section>`;
function groups(key){const map=new Map();for(const s of data.entries){const k=s[key];if(!map.has(k))map.set(k,{key:k,revenue:0,cogs:0,expenses:0,profit:0,quantity:0});for(const f of ['revenue','cogs','expenses','profit','quantity'])map.get(k)[f]+=s[f]}return [...map.values()]}
function groupTable(key){return table([key==='product_id'?'Товар':'Маркетплейс','Продано − возвраты','Выручка','FIFO','Расходы','Прибыль','Маржа'],groups(key).map(g=>`<tr><td>${key==='product_id'?`<div class="name">${name(g.key)}</div><div class="sku">${data.products.find(p=>p.id===g.key).sku}</div>`:badge(g.key)}</td><td>${g.quantity} шт.</td><td>${money(g.revenue)}</td><td>${money(g.cogs)}</td><td>${money(g.expenses)}</td><td>${profit(g.profit)}</td><td><span class="margin" title="${g.revenue===0?'Нет выручки: маржинальность не рассчитывается':'Прибыль / выручка × 100%'}">${pct(margin(g.profit,g.revenue))}</span></td></tr>`))}
function salesTable(){return table(['Дата / площадка','Товар','Количество','Выручка','Себестоимость FIFO','Расходы','Прибыль'],data.sales.map(s=>`<tr><td>${dt(s.date)}<div class="sku">${badge(s.marketplace)}</div></td><td>${name(s.product_id)}<div class="sku">ID площадки: ${esc(s.external_product_id)}</div></td><td>${s.quantity} шт.</td><td>${money(s.revenue)}</td><td><details><summary>${money(s.cogs)}</summary>${s.allocations.map(a=>`<p>Партия #${a.receipt_id} от ${dt(a.date)}${a.return_id?` · возврат #${a.return_id}`:''}<br>${a.quantity} × ${money(a.unit_cost)} = ${money(a.cost)}</p>`).join('')}</details></td><td><details><summary>${money(s.expenses)}</summary><p>Комиссия: ${money(s.commission)}<br>Логистика: ${money(s.logistics)}<br>Реклама: ${money(s.advertising)}</p></details></td><td>${profit(s.profit)}</td></tr>`))}
const categories={commission:'Комиссия',logistics:'Логистика',advertising:'Реклама',other:'Прочие расходы'};
function returnsTable(){return table(['Возврат / дата','Исходная продажа','Товар / площадка','Количество','Возврат покупателю','Восстановлено FIFO','Влияние на прибыль'],data.returns.map(r=>`<tr><td>#${r.id} · ${dt(r.date)}</td><td>#${r.sale_id}</td><td>${name(r.product_id)}<div class="sku">${badge(r.marketplace)} · ${esc(r.external_product_id)}</div></td><td>${-r.quantity} шт.</td><td>${money(-r.revenue)}</td><td><details><summary>${money(-r.cogs)}</summary>${r.allocations.map(a=>`<p>Партия #${a.receipt_id}: ${a.quantity} × ${money(a.unit_cost)} = ${money(a.cost)}</p>`).join('')}</details></td><td>${profit(r.profit)}</td></tr>`))}
function expenseTable(){return table(['Дата / источник','Товар / площадка','Категория','Сумма','Комментарий'],data.expenses.map(e=>`<tr><td>${dt(e.date)}<div class="sku">${e.source}</div></td><td>${name(e.product_id)}<div class="sku">${badge(e.marketplace)}</div></td><td>${categories[e.category]}</td><td>${money(e.amount)}</td><td>${esc(e.note)}</td></tr>`))}
function render(){updatePageAction();if(reportLoading)return;updateFilterScope();const t=data.totals;const inventoryValue=data.inventory.reduce((a,r)=>a+r.value,0);const inventoryQty=data.inventory.reduce((a,r)=>a+r.quantity,0);let html='';
if(view==='overview'){
html=`<section class="cards">${[['Управленческая прибыль',money(t.profit),t.margin===null?'Маржинальность — · Нет выручки':`Маржинальность ${pct(t.margin)}`,'↗','featured'],['Выручка',money(t.revenue),`${t.quantity} шт. за вычетом ${t.returned_quantity} возвратов`,'↗',''],['Расходы площадок',money(t.expenses),'Комиссия, логистика, реклама и прочее','↘',''],['В товарных остатках',money(inventoryValue),`${inventoryQty} шт. · Общий склад всех площадок`,'▦','']].map(([label,value,note,icon,cls])=>`<div class="card ${cls}"><span class="card-label">${label}</span><span class="card-icon">${icon}</span><div class="card-value">${value}</div><div class="card-note">${note}</div></div>`).join('')}</section>`;
const gs=groups('marketplace');
html+=`<div class="grid"><section class="panel"><div class="panel-head"><div><h2>Результаты по площадкам</h2><small>Выручка и прибыль за выбранный период</small></div><span class="pill">₽</span></div>${financialChart(gs,money,esc)}</section><section class="panel"><div class="panel-head"><div><h2>Структура расходов</h2><small>Где расходуются деньги</small></div></div><div class="expense-total">${money(t.expenses)}</div>${[['Комиссия',t.commission,'#47775a'],['Логистика',t.logistics,'#91aa75'],['Реклама',t.advertising,'#d0dabc'],['Прочие',t.other,'#b3b8c5']].map(([label,n,color])=>`<div class="expense-row"><div class="expense-line"><span>${label}</span><b>${money(n)} <span class="subtle">· ${pct(t.expenses?n/t.expenses*100:0)}</span></b></div><div class="track"><div style="width:${t.expenses?n/t.expenses*100:0}%;background:${color}"></div></div></div>`).join('')}<div class="note">Себестоимость проданного товара: ${money(t.cogs)}<br>Прибыль = выручка − себестоимость − расходы площадок</div></section></div>`;
html+=panel('Эффективность товаров','Какие товары зарабатывают для бизнеса',groupTable('product_id'),'<span class="pill">FIFO</span>');html+=panel('Показатели маркетплейсов','Сравнение каналов продаж',groupTable('marketplace'));html+=panel('Из чего складывается результат','Раскройте себестоимость или расходы, чтобы проверить расчёт',salesTable());html+=panel('Возвраты за период','Влияние на финансовый результат',returnsTable());html+=panel('Все расходы за период','Встроенные расходы продаж и отдельные операции',expenseTable());
}else if(view==='sync')html=sourcesLoaded?syncPage():panel('Обновления данных','Журнал загружается отдельно от финансового отчёта',sourcesError?`<div role="alert">${esc(sourcesError)}</div><button class="text-action" id="retry-sources">Повторить загрузку</button>`:'<div class="empty" role="status">Загружаем журнал…</div>');
else if(view==='returns')html=panel('Возвраты покупателей','Возврат уменьшает выручку и себестоимость, восстанавливает товар на складе по стоимости исходного списания.',returnsTable());
else if(view==='expenses')html=panel('Расходы','Расходы из продаж и отдельные операции. Каждая сумма учитывается в отчёте один раз.',expenseTable());
else if(view==='listings')html=panel('Карточки площадок','Внешние идентификаторы сопоставлены единому товару. Демонстрационные ID можно дополнить своими.',table(['Внутренний товар / SKU','Площадка','Внешний ID'],data.listings.map(l=>`<tr><td><div class="name">${name(l.product_id)}</div><div class="sku">${data.products.find(p=>p.id===l.product_id).sku}</div></td><td>${badge(l.marketplace)}</td><td>${esc(l.external_product_id)}</td></tr>`)))+panel('Добавить сопоставление','Один внешний ID уникален внутри площадки. Один товар может иметь несколько карточек.',`<form id="listing-form"><div class="form-grid"><label>Внутренний товар<select name="product_id">${data.products.map(p=>`<option value="${p.id}">${p.name}</option>`).join('')}</select></label><label>Площадка<select name="marketplace"><option>Ozon</option><option>WB</option></select></label><label>Внешний ID товара<input name="external_product_id" maxlength="100" required placeholder="Например, 123456789"></label></div><div id="listing-error" role="alert"></div><button class="primary">Добавить карточку</button></form>`);
else if(view==='sales')html=panel('Продажи и детализация FIFO','Себестоимость учитывает все предшествующие операции, включая операции до начала периода. Возвраты отражены отдельно в разделе «Возвраты»',salesTable());
else if(view==='receipts')html=panel('Поступления товаров','Фильтр площадки не применяется: поступления относятся к общему складу',table(['Партия / дата','Товар','Количество','Цена закупки','Стоимость'],data.receipts.map(r=>`<tr><td>#${r.id} · ${dt(r.date)}</td><td>${name(r.product_id)}</td><td>${r.quantity} шт.</td><td>${money(r.unit_cost)}</td><td>${money(r.quantity*r.unit_cost)}</td></tr>`)));
else html=panel('Товарные остатки',`На ${dt($('#end').value)} · Общий склад всех площадок · Начало периода не влияет на остаток`,table(['Товар / партия','Количество','Стоимость FIFO'],data.inventory.map(r=>`<tr><td><div class="name">${name(r.product_id)}</div>${r.lots.map(l=>`<div class="sku">#${l.id} от ${dt(l.date)} · ${l.return_id?`возврат #${l.return_id} · `:''}${l.remaining} × ${money(l.unit_cost)}</div>`).join('')}</td><td>${r.quantity} шт.</td><td>${money(r.value)}</td></tr>`)))+`<div class="note">В товарных остатках ${money(inventoryValue)}. Остатки рассчитываются по всем продажам до конца выбранного периода.</div>`;
$('#content').innerHTML=html;
if(view==='sync'&&sourcesLoaded)bindSync();
if($('#retry-sources'))$('#retry-sources').onclick=()=>loadSources(true);
if(view==='listings')$('#listing-form').onsubmit=async e=>{e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;try{const f=new FormData(e.target);const res=await fetch('/api/listings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({product_id:Number(f.get('product_id')),marketplace:f.get('marketplace'),external_product_id:f.get('external_product_id')})});const result=await res.json();if(!res.ok)throw Error(result.error);e.target.reset();showNotice('Карточка площадки добавлена.');invalidateSources();await load()}catch(e){$('#listing-error').textContent=e.message}finally{button.disabled=false}};
}
function filterParams(){return new URLSearchParams({start:$('#start').value,end:$('#end').value,market:$('#market').value,product:$('#product').value})}
function updateFilterScope(){
 const scope=$('#filter-scope');
 scope.textContent=['overview','inventory'].includes(view)?'Остатки — на конец периода, общий склад всех площадок. Фильтр площадки применяется к продажам, возвратам и расходам.':view==='receipts'?'Поступления относятся к общему складу: фильтр площадки к ним не применяется.':['listings','sync'].includes(view)?'Этот раздел показывает все записи независимо от фильтров отчёта.':'';
 scope.hidden=!scope.textContent;
}
async function load(){
 const sequence=++loadSequence;loadController?.abort();loadController=new AbortController();
 reportLoading=true;updatePageAction();$('#error').textContent='';$('#content').setAttribute('aria-busy','true');$('#content').innerHTML='<div class="empty" role="status">Обновляем показатели…</div>';
 try{
  const start=$('#start').value,end=$('#end').value;
  if(!start||!end||start>end)throw Error('Укажите корректный период: начало не позднее окончания.');
  const q=filterParams();const res=await fetch('/api/report?'+q,{signal:loadController.signal});
  if(!res.ok){const result=await res.json();throw Error(result.error||'Не удалось получить данные')}
  const result=await res.json();if(sequence!==loadSequence)return false;
  data=result;appliedParams=q.toString();
  if($('#product').options.length===1){const opts=data.products.map(p=>`<option value="${p.id}">${p.name}</option>`).join('');$('#product').insertAdjacentHTML('beforeend',opts);$('#form-product').innerHTML=opts}
  $('.demo').textContent=data.mode==='demo'?'ЧИСТАЯ ДЕМОБАЗА':data.mode==='hosted'?'ОНЛАЙН-ДЕМОНСТРАЦИЯ':'ЛОКАЛЬНАЯ БАЗА';
  if($('#runtime-label'))$('#runtime-label').textContent=data.mode==='hosted'?'Онлайн-демонстрация':'Локальная версия';
  if($('#storage-note'))$('#storage-note').textContent=data.mode==='hosted'?'Тестовые данные в облачной базе':'Данные хранятся на устройстве';
  syncListings();syncReturnSales();reportLoading=false;render();
  if(view==='sync'&&!sourcesLoaded)await loadSources();
  return true;
 }catch(e){
  if(sequence!==loadSequence||e.name==='AbortError')return false;
  data=null;$('#content').innerHTML='';$('#error').textContent=e.message;return false;
 }finally{if(sequence===loadSequence){reportLoading=false;$('#content').setAttribute('aria-busy','false');updatePageAction()}}
}
function showNotice(message,operation=null){
 const box=$('#notice');box.replaceChildren();box.hidden=false;
 const text=document.createElement('span');text.textContent=message;box.append(text);
 if(operation&&((operation.date<$('#start').value)||(operation.date>$('#end').value))){
  const hint=document.createElement('span');hint.textContent=' Дата операции вне выбранного периода.';box.append(hint);
  const button=document.createElement('button');button.className='text-action';button.textContent='Показать период операции';button.onclick=()=>{$('#start').value=operation.date;$('#end').value=operation.date;$('#product').value='';$('#market').value='';load()};box.append(button);
 }else if(operation&&((operation.marketplace&&$('#market').value&&operation.marketplace!==$('#market').value)||(operation.product_id&&$('#product').value&&String(operation.product_id)!==$('#product').value))){
  const hint=document.createElement('span');hint.textContent=' Операция сохранена, но скрыта выбранными фильтрами.';box.append(hint);
 }
}
for(const el of document.querySelectorAll('.filters input,.filters select'))el.addEventListener('change',load);
for(const el of document.querySelectorAll('nav button'))el.onclick=()=>{view=el.dataset.view;document.querySelector('nav .active').classList.remove('active');el.classList.add('active');$('#title').textContent=el.querySelector('span').textContent;$('#breadcrumb').textContent=$('#title').textContent;updatePageAction();if(data&&!reportLoading)render();if(view==='sync'&&data&&!reportLoading)loadSources()};
$('#reset').onclick=()=>{$('#start').value='2026-12-01';$('#end').value='2026-12-31';$('#market').value='';$('#product').value='';load()};
const pageActions={
 overview:{label:'Добавить операцию'},
 sales:{label:'Добавить продажу',kind:'sales'},
 receipts:{label:'Добавить поступление',kind:'receipts'},
 inventory:{label:'Добавить поступление',kind:'receipts'},
 returns:{label:'Добавить возврат',kind:'returns'},
 expenses:{label:'Добавить расход',kind:'expenses'},
 listings:{label:'Добавить карточку'},
 sync:{label:'Загрузить операцию'}
};
function updatePageAction(){$('#add').hidden=view==='overview';$('#add').textContent='＋ '+pageActions[view].label;$('#add').disabled=!data||reportLoading||(view==='sync'&&!sourcesLoaded);$('#export').hidden=view!=='overview';$('#export').disabled=!data||reportLoading}
function focusForm(selector,field){const form=$(selector);form.scrollIntoView({behavior:'smooth',block:'center'});form.querySelector(field).focus({preventScroll:true})}
$('#export').onclick=()=>{if(appliedParams&&!reportLoading&&data)window.location.assign('/api/export?'+appliedParams)};
$('#add').onclick=()=>{
 if(view==='listings'){focusForm('#listing-form','[name="external_product_id"]');return}
 if(view==='sync'){syncEdit=null;syncNotice='';render();focusForm('#sync-form','[name="external_id"]');return}
 openOperation(pageActions[view].kind||'receipts');
};$('#close').onclick=()=>$('#modal').close();function syncListings(){if(!data)return;const previous=$('#form-listing').value;const listings=data.listings.filter(l=>l.product_id===Number($('#form-product').value)&&l.marketplace===$('#form-market').value);$('#form-listing').innerHTML=listings.map(l=>`<option value="${l.id}">${esc(l.external_product_id)}</option>`).join('')||'<option value="">Нет карточек — добавьте в «Карточки площадок»</option>';if(listings.some(l=>String(l.id)===previous))$('#form-listing').value=previous}
function syncReturnSales(){if(!data)return;const previous=$('#form-sale').value;const sales=data.sale_options.filter(s=>s.returnable_quantity>0);$('#form-sale').innerHTML=sales.map(s=>`<option value="${s.id}">#${s.id} · ${dt(s.date)} · ${name(s.product_id)} · ${s.marketplace} · ${esc(s.external_product_id)} · доступно ${s.returnable_quantity} шт.</option>`).join('')||'<option value="">Нет продаж для возврата до конца выбранного периода</option>';if(sales.some(s=>String(s.id)===previous))$('#form-sale').value=previous;updateReturnHint()}
function updateReturnHint(){const sale=data?.sale_options.find(s=>s.id===Number($('#form-sale').value));$('#return-hint').textContent=sale?`Цена возврата: ${money(sale.unit_price)} за шт. Можно вернуть ещё ${sale.returnable_quantity} шт.`:'Расширьте период, если исходная продажа не найдена.';const qty=$('[name="quantity"]');if($('#kind').value==='returns'&&sale)qty.max=sale.returnable_quantity;else qty.removeAttribute('max')}
function updateKind(){const kind=$('#kind').value;for(const [id,show] of [['product-label',kind!=='returns'],['quantity-label',kind!=='expenses'],['price-label',['receipts','sales'].includes(kind)],['sale-fields',kind==='sales'],['return-fields',kind==='returns'],['expense-fields',kind==='expenses']]){const section=$('#'+id);section.hidden=!show;for(const input of section.querySelectorAll('input,select'))input.disabled=!show}syncListings();syncReturnSales()}
function openOperation(kind){
 $('#kind').value=kind;updateKind();
 const contextual=view!=='overview';
 $('#kind').closest('label').hidden=contextual;
 $('.dialog-head h2').textContent=contextual?pageActions[view].label:'Новая операция';
 $('.submit').textContent={sales:'Сохранить продажу',receipts:'Сохранить поступление',returns:'Сохранить возврат',expenses:'Сохранить расход'}[kind];
 $('#form-error').textContent='';$('#modal').showModal();
}
$('#kind').onchange=()=>{updateKind();$('.submit').textContent={sales:'Сохранить продажу',receipts:'Сохранить поступление',returns:'Сохранить возврат',expenses:'Сохранить расход'}[$('#kind').value]};$('#form-sale').onchange=updateReturnHint;$('#form-product').onchange=syncListings;$('#form-market').onchange=syncListings;
$('#operation').onsubmit=async e=>{e.preventDefault();const button=$('.submit');button.disabled=true;try{const f=new FormData(e.target),kind=f.get('kind');const body={date:f.get('date'),product_id:Number(f.get('product_id')),quantity:Number(f.get('quantity'))};if(['receipts','sales'].includes(kind))body[kind==='receipts'?'unit_cost':'unit_price']=Math.round(Number(f.get('price'))*100);
if(kind==='returns'){body.sale_id=Number(f.get('sale_id'));delete body.product_id}
if(kind==='expenses'){delete body.quantity;body.marketplace=f.get('expense_marketplace');body.category=f.get('category');body.amount=Math.round(Number(f.get('amount'))*100);body.note=f.get('note')}if(kind==='sales'){body.marketplace=f.get('marketplace');body.listing_id=Number(f.get('listing_id'));for(const k of ['commission','logistics','advertising'])body[k]=Math.round(Number(f.get(k))*100)}const res=await fetch('/api/'+kind,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const result=await res.json();if(!res.ok)throw Error(result.error);
const saved=kind==='returns'?{...body,...data.sale_options.find(s=>s.id===body.sale_id),date:body.date}:body;
$('#modal').close();e.target.reset();$('#kind').value=kind;updateKind();invalidateSources();
showNotice({receipts:'Поступление добавлено.',sales:'Продажа добавлена.',returns:'Возврат добавлен.',expenses:'Расход добавлен.'}[kind]+' Показатели пересчитаны.',saved);
await load()}catch(e){$('#form-error').textContent=e.message}finally{button.disabled=false}};
load();
