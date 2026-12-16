const {test}=require('node:test');const assert=require('node:assert/strict');const fs=require('node:fs');const vm=require('node:vm');
const app=fs.readFileSync('static/app.js','utf8');
function loader(){
 const fields={'#start':{value:'2026-12-01'},'#end':{value:'2026-12-31'},'#market':{value:'Ozon'},'#product':{value:'',options:[{},{}]},'#error':{textContent:''},'#content':{innerHTML:'',setAttribute(){}},'.demo':{textContent:''}};
 const requests=[],renders=[];
 const ctx={URLSearchParams,AbortController,$:s=>fields[s],fetch:(url,options)=>new Promise(resolve=>requests.push({url,options,resolve})),updatePageAction(){},syncListings(){},syncReturnSales(){},render(){renders.push(vm.runInContext('data.marker',ctx))}};
 vm.createContext(ctx);vm.runInContext("let data=null,view='overview',reportLoading=false,loadSequence=0,loadController=null,appliedParams='';"+app.slice(app.indexOf('function filterParams()'),app.indexOf("for(const el of document.querySelectorAll('.filters")),ctx);
 return {ctx,fields,requests,renders,load:()=>vm.runInContext('load()',ctx)};
}
test('last filter wins even when an aborted server response arrives late',async()=>{
 const t=loader();const first=t.load();t.fields['#market'].value='WB';const second=t.load();
 assert.equal(t.requests[0].options.signal.aborted,true);
 t.requests[1].resolve({ok:true,json:async()=>({marker:'WB'})});await second;
 t.requests[0].resolve({ok:true,json:async()=>({marker:'Ozon'})});await first;
 assert.deepEqual(t.renders,['WB']);assert.equal(vm.runInContext('data.marker',t.ctx),'WB');
});
test('latest failed report clears stale values and exposes an error',async()=>{
 const t=loader();const pending=t.load();t.requests[0].resolve({ok:false,json:async()=>({error:'Ошибка отчёта'})});assert.equal(await pending,false);
 assert.equal(t.fields['#content'].innerHTML,'');assert.equal(t.fields['#error'].textContent,'Ошибка отчёта');assert.equal(vm.runInContext('data',t.ctx),null);
});
test('chart handles losses, zero and mixed values within fixed geometry',()=>{
 const ctx={Intl};vm.createContext(ctx);vm.runInContext(fs.readFileSync('static/chart.js','utf8'),ctx);
 for(const groups of [[{key:'WB',revenue:0,profit:-30000}],[{key:'WB',revenue:-150000,profit:-70000}],[{key:'Ozon',revenue:100,profit:200},{key:'WB',revenue:500,profit:-1000}]]){
  const svg=ctx.financialChart(groups,n=>String(n),s=>String(s));
  assert.ok(!svg.includes('NaN')&&!svg.includes('Infinity'));
  for(const rect of svg.matchAll(/<rect x="[^"]+" y="([^"]+)" width="[^"]+" height="([^"]+)"/g)){
   const y=Number(rect[1]),height=Number(rect[2]);assert.ok(y>=30&&height>=0&&y+height<=170.000001);
  }
  assert.ok(svg.includes('отрицательные значения ниже нуля'));
 }
 assert.ok(ctx.financialChart([{key:'WB',revenue:0,profit:0}],String,String).includes('равны нулю'));
});
test('save notice explains operations outside the selected period',()=>{
 const t=loader(),nodes=[];t.fields['#notice']={replaceChildren(){nodes.length=0},append(node){nodes.push(node)}};
 t.ctx.document={createElement:()=>({})};
 vm.runInContext("showNotice('Продажа добавлена.',{date:'2027-01-02'})",t.ctx);
 assert.ok(nodes.some(n=>n.textContent.includes('вне выбранного периода')));
 assert.ok(nodes.some(n=>n.textContent==='Показать период операции'));
});
