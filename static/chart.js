// Signed scale shared by revenue and profit. Geometry stays inside the plot.
function chartDomain(groups){
 const values=groups.flatMap(g=>[g.revenue,g.profit]);
 return {min:Math.min(0,...values),max:Math.max(0,...values)};
}
function financialChart(groups,formatMoney,escapeText){
 if(!groups.length)return '<div class="empty">За выбранный период операций нет</div>';
 const {min,max}=chartDomain(groups);
 if(min===max)return '<div class="empty">Выручка и прибыль за период равны нулю</div>';
 const top=30,bottom=170,left=78,right=510,width=right-left;
 const y=value=>bottom-(value-min)/(max-min)*(bottom-top);
 const zero=y(0),step=width/groups.length,barWidth=Math.min(38,step/4);
 const axisMoney=value=>new Intl.NumberFormat('ru-RU',{notation:'compact',maximumFractionDigits:1}).format(value/100)+' ₽';
 let svg=`<svg viewBox="0 0 520 230" role="img" aria-label="Выручка и прибыль по площадкам; отрицательные значения ниже нуля"><title>Выручка и прибыль по площадкам</title><line x1="${left}" x2="${right}" y1="${zero}" y2="${zero}" stroke="#9cae9f"/><text x="3" y="${zero+4}" font-size="10" fill="#7c8b80">0 ₽</text>`;
 for(const value of [min,max])if(value!==0)svg+=`<line x1="${left}" x2="${right}" y1="${y(value)}" y2="${y(value)}" stroke="#e8ede7" stroke-dasharray="3 4"/><text x="3" y="${y(value)+4}" font-size="10" fill="#7c8b80">${escapeText(axisMoney(value))}</text>`;
 groups.forEach((g,index)=>{
  const center=left+step*(index+.5),label=g.key==='WB'?'Wildberries':g.key;
  [g.revenue,g.profit].forEach((value,i)=>{
   const x=center+(i===0?-barWidth-4:4),barY=Math.min(zero,y(value)),height=Math.abs(y(value)-zero);
   const color=value<0?(i===0?'#dfb4aa':'#b85b4b'):(i===0?'#c9d4c3':'#467e5a');
   svg+=`<rect x="${x}" y="${barY}" width="${barWidth}" height="${height}" rx="3" fill="${color}"><title>${escapeText(label)} · ${i===0?'Выручка':'Прибыль'}: ${escapeText(formatMoney(value))}</title></rect><text x="${x+barWidth/2}" y="${value<0?y(value)+15:barY-8}" text-anchor="middle" font-size="10" fill="#596d5d">${escapeText(formatMoney(value))}</text>`;
  });
  svg+=`<text x="${center}" y="218" text-anchor="middle" font-size="11" fill="#64766a">${escapeText(label)}</text>`;
 });
 return `<div class="financial-chart">${svg}</svg></div><div class="legend"><span><i class="light"></i>Выручка</span><span><i></i>Прибыль</span><span><i class="loss"></i>Отрицательное значение</span></div>`;
}
