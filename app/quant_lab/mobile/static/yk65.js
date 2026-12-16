(function(){'use strict';
const $=id=>document.getElementById(id);
const apiUrl=path=>String((window.FX_RUNTIME_CONFIG||{}).apiBaseUrl||'').replace(/\/$/,'')+path;
const fmt=x=>Number.isFinite(Number(x))?Number(x).toFixed(5):'—';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function setChartZoom(id,action){const svg=$(id);if(!svg)return;const base=(svg.dataset.baseViewBox||'0 0 1000 420').trim().split(/\s+/).map(Number);const bx=base[0]||0,by=base[1]||0,bw=base[2]||1000,bh=base[3]||420;let z=Number(svg.dataset.zoom||1);z=action==='reset'?1:action==='in'?Math.min(5,z*1.25):Math.max(1,z/1.25);svg.dataset.zoom=String(z);const w=bw/z,h=bh/z,cx=bx+bw/2,cy=by+bh/2;svg.setAttribute('viewBox',(cx-w/2)+' '+(cy-h/2)+' '+w+' '+h);svg.setAttribute('aria-label',(svg.getAttribute('aria-label')||'نمودار')+' · بزرگ‌نمایی '+z.toFixed(2)+' برابر');}
document.addEventListener('click',event=>{const b=event.target.closest('[data-yk-zoom]');if(b)setChartZoom(b.dataset.target,b.dataset.ykZoom);});
document.querySelectorAll('svg[id^="ykPath"]').forEach(svg=>{svg.addEventListener('wheel',event=>{if(!event.ctrlKey&&!event.shiftKey)return;event.preventDefault();setChartZoom(svg.id,event.deltaY<0?'in':'out');},{passive:false});});
function lineSvg(values,w=700,h=230,pad=24){const xs=values.map(Number).filter(Number.isFinite);if(xs.length<2)return '<text x="350" y="115" fill="#a8bbd2" text-anchor="middle">داده کافی نیست</text>';const lo=Math.min(...xs),hi=Math.max(...xs),span=hi-lo||1;const pts=xs.map((v,i)=>(pad+i*(w-2*pad)/(xs.length-1))+','+(h-pad-(v-lo)*(h-2*pad)/span)).join(' ');return '<path d="M'+pts.replace(/ /g,' L')+'" fill="none" stroke="#55c8ff" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>';}
function renderWave(rows,wave){
 const data=(rows||[]).filter(r=>Number.isFinite(Number(r.close))&&Number(r.close)>0&&Number.isFinite(Number(r.ts))).sort((a,b)=>Number(a.ts)-Number(b.ts));
 const svg=$('ykWaveChart'),label=$('ykWaveText'),W=700,H=230,left=76,right=18,top=22,bottom=188;
 if(data.length<2){svg.innerHTML='<text x="350" y="115" fill="#e9bc48" text-anchor="middle">داده معتبر موج کافی نیست</text>';label.textContent='برای ترسیم موج، دست‌کم دو کندل بسته‌شده با قیمت و زمان معتبر لازم است.';return;}
 const vals=data.map(r=>Number(r.close)),lo=Math.min(...vals),hi=Math.max(...vals),span=hi-lo||Math.max(Math.abs(hi)*1e-6,1e-8),X=i=>left+i*(W-left-right)/(data.length-1),Y=v=>bottom-(v-lo)*(bottom-top)/span,parts=['<rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 for(let g=0;g<=4;g++){const y=top+(bottom-top)*g/4,p=hi-(hi-lo)*g/4;parts.push('<path d="M'+left+' '+y+'H'+(W-right)+'" stroke="#29415d" stroke-dasharray="3 5"/><text x="'+(left-8)+'" y="'+(y+3)+'" fill="#8fa9c4" font-size="10" text-anchor="end">'+fmt(p)+'</text>');}
 parts.push('<text x="12" y="15" fill="#b5c6d9" font-size="10">قیمت</text>');
 const points=vals.map((v,i)=>X(i)+','+Y(v)).join(' ');
 parts.push('<polyline points="'+points+'" fill="none" stroke="#55c8ff" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>');
 const last=data[data.length-1];parts.push('<circle cx="'+X(data.length-1)+'" cy="'+Y(Number(last.close))+'" r="4" fill="#50e0c2"/><text x="'+(X(data.length-1)-4)+'" y="'+(Y(Number(last.close))-9)+'" fill="#50e0c2" font-size="10" text-anchor="end">'+fmt(last.close)+'</text>');
 [0,Math.floor((data.length-1)/2),data.length-1].forEach((i,j)=>{const d=new Date(Number(data[i].ts));const t=d.toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});parts.push('<text x="'+X(i)+'" y="211" fill="#8fa9c4" font-size="9" text-anchor="'+(j===0?'start':j===2?'end':'middle')+'">'+esc(t)+'</text>');});
 parts.push('<text x="'+(W-right)+'" y="226" fill="#b5c6d9" font-size="9" text-anchor="end">زمان کندل‌های بسته‌شده</text>');
 svg.innerHTML=parts.join('');
 label.textContent='قیمت بسته‌شدن واقعی با محور قیمت و زمان · '+data.length+' کندل · از '+fmt(vals[0])+' تا '+fmt(vals[vals.length-1])+(wave?' · جهت ۲۰ کندلی: '+wave.direction+' · حرکت ۵ کندلی: '+Number(wave.five_bar_log_move).toFixed(6)+' · حرکت ۲۰ کندلی: '+Number(wave.twenty_bar_log_move).toFixed(6)+' · وضعیت پیوت: '+wave.pivot_confirmation:' · وضعیت موج در خروجی موتور موجود نیست');
}
function renderWavelet(w,chartRows){
 const energy=(w||{}).detail_energy||{},keys=[1,2],valid=(chartRows||[]).filter(r=>Number.isFinite(Number(r.close))&&Number(r.close)>0&&Number.isFinite(Number(r.ts))).sort((a,b)=>Number(a.ts)-Number(b.ts));
 const svg=$('ykWaveletChart'),label=$('ykWaveletText'),W=900,H=280,left=88,right=22,top=14,lane=122;
 svg.setAttribute('viewBox','0 0 '+W+' '+H);
 if(!valid.length||!(w||{}).transform){svg.innerHTML='<text x="450" y="250" fill="#e9bc48" text-anchor="middle">داده معتبر موجک در دسترس نیست</text>';label.textContent='برای نمایش ضرایب موجک، سری قیمت واقعی و خروجی تبدیل Haar لازم است.';return;}
 const returns=[];
 for(let i=1;i<valid.length;i++){const a=Number(valid[i-1].close),b=Number(valid[i].close);if(a>0&&b>0)returns.push({value:Math.log(b/a),ts:Number(valid[i].ts)});}
 const recent=returns.slice(-128),parts=['<rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 keys.forEach((scale,idx)=>{
  const block=2*scale,start=recent.length-(Math.floor(recent.length/block)*block),coeff=[];
  for(let offset=start;offset+block<=recent.length;offset+=block){
   const leftBlock=recent.slice(offset,offset+scale),rightBlock=recent.slice(offset+scale,offset+block);
   if(leftBlock.length!==scale||rightBlock.length!==scale)continue;
   const mean=a=>a.reduce((s,p)=>s+p.value,0)/a.length;
   coeff.push({value:(mean(leftBlock)-mean(rightBlock))/Math.sqrt(2),ts:rightBlock[rightBlock.length-1].ts});
  }
  const y0=top+idx*lane,mid=y0+58;
  parts.push('<rect x="8" y="'+y0+'" width="884" height="114" rx="8" fill="'+(idx%2?'#0c1d30':'#0a192a')+'" stroke="#29415d"/>');
  parts.push('<text x="18" y="'+(y0+17)+'" fill="#eaf4ff" font-size="12" font-weight="700">Haar · مقیاس '+scale+' (پنجره '+block+' بازده)</text>');
  if(coeff.length<2){parts.push('<text x="450" y="'+(mid+4)+'" fill="#e9bc48" text-anchor="middle">برای این مقیاس، تاریخچه کافی نیست</text>');return;}
  const maxAbs=Math.max(...coeff.map(p=>Math.abs(p.value)),1e-12),x0=left,x1=W-right,step=(x1-x0)/(coeff.length-1),Y=v=>mid-(v/maxAbs)*34;
  parts.push('<path d="M'+x0+' '+mid+'H'+x1+'" stroke="#7890aa" stroke-dasharray="3 4"/>');
  const pts=coeff.map((p,i)=>(x0+i*step)+','+Y(p.value)).join(' ');
  parts.push('<polyline points="'+pts+'" fill="none" stroke="#55c8ff" stroke-width="1.8" stroke-linejoin="round"/>');
  coeff.forEach((p,i)=>{const x=x0+i*step,y=Y(p.value);parts.push('<circle cx="'+x+'" cy="'+y+'" r="2" fill="#8de8d0"/>');});
  const first=new Date(coeff[0].ts).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}),last=new Date(coeff[coeff.length-1].ts).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
  parts.push('<text x="'+x0+'" y="'+(y0+105)+'" fill="#8fa9c4" font-size="9">'+esc(first)+'</text><text x="'+x1+'" y="'+(y0+105)+'" fill="#8fa9c4" font-size="9" text-anchor="end">'+esc(last)+'</text>');
 });
 svg.innerHTML=parts.join('');
 label.textContent='فقط دو مقیاس مجاز موجک نمایش داده می‌شود: پنجره‌های Haar برابر ۱۰ و ۲۰ دقیقه، محاسبه‌شده از بازده کندل‌های M5 بسته‌شده و به‌صورت علّی. مقیاس‌های ۴۰ و ۸۰ دقیقه حذف شده‌اند و در این ماژول موجک محسوب نمی‌شوند. انرژی تجمیعی موتور: '+keys.map(k=>'S'+k+' '+(Number.isFinite(Number(energy['scale_'+k]))?Number(energy['scale_'+k]).toExponential(2):'—')).join(' · ')+'. این ضرایب ابزار تحلیل‌اند و به‌تنهایی پیش‌بینی یا احتمال برد نیستند.';
}
function renderFuture(path){const rows=(path||[]).filter(x=>Number.isFinite(Number(x.q50)));if(!rows.length){$('ykFutureChart').innerHTML='';$('ykFutureText').innerHTML='<div class="yk-row">مسیر آینده در دسترس نیست.</div>';return;}const lo=Math.min(...rows.map(x=>Number(x.q05))),hi=Math.max(...rows.map(x=>Number(x.q95))),span=hi-lo||1;const y=v=>220-((v-lo)/span)*185;const x=i=>30+i*640/Math.max(1,rows.length-1);const upper=rows.map((r,i)=>x(i)+','+y(Number(r.q95))).join(' '),lower=rows.slice().reverse().map((r,j)=>{const i=rows.length-1-j;return x(i)+','+y(Number(r.q05));}).join(' '),median=rows.map((r,i)=>x(i)+','+y(Number(r.q50))).join(' ');$('ykFutureChart').innerHTML='<polygon points="'+upper+' '+lower+'" fill="#5ca9ff" opacity=".18"/><polyline points="'+median+'" fill="none" stroke="#49d6a0" stroke-width="3"/><text x="30" y="18" fill="#a8bbd2">q05–q95 · مسیر میانه q50</text>';$('ykFutureText').innerHTML='<div class="yk-row">قیمت میانه افق: '+fmt(rows[rows.length-1].q50)+' · بازه q05–q95: '+fmt(rows[rows.length-1].q05)+' تا '+fmt(rows[rows.length-1].q95)+'</div><div class="yk-row">این بازه از بازنمونه‌گیری بلوکی بازده‌های OHLC گذشته ساخته شده؛ کالیبره نشده و احتمال واقعی یا توزیع نقاط برگشت نیست.</div>';}
function renderMultiLayer(map){
const frames=['D1','H4','M15','M5'];
if(!map||!Array.isArray(map.layers)){ $('ykPathStatus').textContent='نقشه چندلایه در دسترس نیست.'; return; }
const layerByFrame=Object.fromEntries(map.layers.map(x=>[x.frame,x]));
frames.forEach(frame=>{
 const layer=layerByFrame[frame]||{}, raw=Array.isArray(layer.points)?layer.points:[];
 const hist=Array.isArray(layer.historical_bars)?layer.historical_bars:[];
 const chart=$('ykPath'+frame), textBox=$('ykPath'+frame+'Text');
 if(!chart||!textBox)return;
 const history=hist.filter(r=>Number.isFinite(Number(r.close))&&Number(r.close)>0&&Number.isFinite(Number(r.ts))).sort((a,b)=>Number(a.ts)-Number(b.ts));
 const rows=raw.filter(r=>Number.isFinite(Number(r.q05))&&Number.isFinite(Number(r.q50))&&Number.isFinite(Number(r.q95))&&Number.isFinite(Number(r.event_time_ms))).sort((a,b)=>Number(a.event_time_ms)-Number(b.event_time_ms));
 const originPrice=Number(layer.last_observed_close),originTime=Number(layer.last_observed_bar_ts_ms);
 if(!rows.length||!history.length||!Number.isFinite(originPrice)||originPrice<=0||!Number.isFinite(originTime)||originTime<=0){
  chart.innerHTML='<text x="350" y="115" fill="#e9bc48" text-anchor="middle">داده بسته‌شده و پیش‌بینی معتبر '+frame+' موجود نیست</text>';
  textBox.innerHTML='<div class="yk-row">WAIT · مسیر بدون تاریخچه واقعی، قیمت و زمان آخرین کندل بسته‌شده رسم نمی‌شود.</div>';return;
 }
 const times=[...history.map(r=>Number(r.ts)),originTime,...rows.map(r=>Number(r.event_time_ms))];
 const prices=[...history.map(r=>Number(r.close)),originPrice,...rows.flatMap(r=>[Number(r.q05),Number(r.q50),Number(r.q95)])];
 const lo=Math.min(...prices),hi=Math.max(...prices),pad=(hi-lo||Math.max(Math.abs(hi)*0.00015,0.00001))*0.10,min=lo-pad,max=hi+pad,span=max-min;
 const tMin=Math.min(...times),tMax=Math.max(...times),tSpan=tMax-tMin;
 const W=1000,H=420,left=112,right=30,top=48,bottom=330;
 const X=t=>left+(tSpan>0?(Number(t)-tMin)/tSpan:0.5)*(W-left-right);
 const Y=p=>bottom-((Number(p)-min)/span)*(bottom-top);
 const fmtTime=t=>{try{return new Date(Number(t)).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});}catch(_){return '—';}};
 const parts=['<defs><marker id="ykForecastArrow'+frame+'" markerWidth="15" markerHeight="15" refX="12" refY="6" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 L0 12 L13 6 z" fill="#49d6a0"/></marker></defs><rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 for(let g=0;g<=4;g++){const p=max-(max-min)*g/4,y=top+(bottom-top)*g/4;parts.push('<path d="M'+left+' '+y+'H'+(W-right)+'" stroke="#29415d" stroke-dasharray="3 5"/><text x="'+(left-9)+'" y="'+(y+3)+'" fill="#a9bdd3" font-size="10" text-anchor="end">'+fmt(p)+'</text>');}
 parts.push('<text x="10" y="15" fill="#dbe8f6" font-size="10">قیمت</text>');
 if(rows.length>1){const upper=rows.map(r=>X(r.event_time_ms)+','+Y(r.q95)).join(' '),lower=rows.slice().reverse().map(r=>X(r.event_time_ms)+','+Y(r.q05)).join(' ');parts.push('<polygon points="'+upper+' '+lower+'" fill="#5ca9ff" opacity=".17"/>');}
 const histPts=history.map(r=>X(r.ts)+','+Y(r.close)).join(' ');
 parts.push('<polyline points="'+histPts+'" fill="none" stroke="#62b8ff" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>');
 const lastBar=history[history.length-1];
 parts.push('<circle cx="'+X(lastBar.ts)+'" cy="'+Y(lastBar.close)+'" r="4.5" fill="#f3c66b" stroke="#091726" stroke-width="2"/><text x="'+(X(lastBar.ts)+7)+'" y="'+(Y(lastBar.close)-10)+'" fill="#f3c66b" font-size="10">آخرین قیمت واقعی</text>');
 const path=[{t:Number(lastBar.ts),p:Number(lastBar.close)},...rows.map(r=>({t:Number(r.event_time_ms),p:Number(r.q50)}))];
 for(let i=0;i<path.length-1;i++){const a=path[i],b=path[i+1];parts.push('<line x1="'+X(a.t)+'" y1="'+Y(a.p)+'" x2="'+X(b.t)+'" y2="'+Y(b.p)+'" stroke="#49d6a0" stroke-width="3.2" stroke-linecap="round" marker-end="url(#ykForecastArrow'+frame+')"/>');}
 parts.push('<text x="'+(X(lastBar.ts)+7)+'" y="'+(Y(lastBar.close)+16)+'" fill="#f3c66b" font-size="10" font-weight="700">مبدأ واقعی</text>');
 const waveNames=rows.length>=8?['۱','۲','۳','۴','۵','A','B','C']:rows.map((r,i)=>String(i+1));
 const waypointLabels=waveNames.map((label,i)=>({label,index:rows.length>=8?Math.round(i*(rows.length-1)/(waveNames.length-1)):i}));
 const used=new Set();
 waypointLabels.forEach(w=>{if(used.has(w.index))return;used.add(w.index);const r=rows[w.index],x=X(r.event_time_ms),y=Y(r.q50),correction=/^[ABC]$/.test(w.label);parts.push('<circle cx="'+x+'" cy="'+y+'" r="'+(correction?5:6)+'" fill="'+(correction?'#f2bd6b':'#d5f7e9')+'" stroke="'+(correction?'#f2bd6b':'#49d6a0')+'" stroke-width="2"/><text x="'+(x+7)+'" y="'+(y-11)+'" fill="'+(correction?'#ffd89a':'#d5f7e9')+'" font-size="15" font-weight="900">'+w.label+'</text>');});
 const layerName=frame==='D1'?'موج اصلی':frame==='H4'?'موج متوسط':'ریزموج';
 parts.push('<text x="'+(W-right)+'" y="24" fill="#f3d18d" font-size="13" font-weight="700" text-anchor="end">'+layerName+' · ساختار الیوت‌مانند نمایشی</text>');
 const turns=Array.isArray(layer.turning_candidates)?layer.turning_candidates:[];
 turns.forEach((t,i)=>{const x=X(t.event_time_ms),y=Y(t.price_q50),isHigh=t.candidate_type==='PROJECTED_HIGH_CANDIDATE',label=isHigh?'قله؟':'کف؟';parts.push('<path d="M'+x+' '+(y-7)+' l7 7 -7 7 -7 -7 z" fill="'+(isHigh?'#ffbf69':'#70c9ff')+'" stroke="#091726" stroke-width="1"/><text x="'+(x+8)+'" y="'+(y+(isHigh?-12:18))+'" fill="'+(isHigh?'#ffcf91':'#91d8ff')+'" font-size="9">'+label+'</text>');});
 [tMin,(tMin+tMax)/2,tMax].forEach((t,j)=>{const anchor=j===0?'start':j===2?'end':'middle';parts.push('<text x="'+X(t)+'" y="358" fill="#a9bdd3" font-size="12" text-anchor="'+anchor+'">'+esc(fmtTime(t))+'</text>');});
 parts.push('<text x="'+left+'" y="397" fill="#8fa9c4" font-size="12">آبی: تاریخچه واقعی · سبز و پیکان‌دار: مسیر میانه آینده · سایه: بازه عدم‌قطعیت · لوزی‌ها: نامزدهای چرخش تأییدنشده</text>');
 chart.setAttribute('viewBox','0 0 '+W+' '+H);chart.dataset.baseViewBox='0 0 '+W+' '+H;chart.innerHTML=parts.join('');setChartZoom(chart.id,'reset');
 const last=rows[rows.length-1],points=rows.map((r,i)=>'<div class="yk-row">گام '+(r.step??i+1)+' · قیمت میانه '+fmt(r.q50)+' · زمان '+esc(fmtTime(r.event_time_ms))+' · فاصله از مبدأ '+esc(r.bars_ahead??r.step??i+1)+' کندل · بازه q05–q95: '+fmt(r.q05)+' تا '+fmt(r.q95)+'</div>').join('');
 const turnHtml=turns.length?turns.map(t=>'<div class="yk-row">چرخش احتمالی مسیر · '+(t.candidate_type==='PROJECTED_HIGH_CANDIDATE'?'قله احتمالی':'دره احتمالی')+' · '+fmt(t.price_q50)+' · '+esc(fmtTime(t.event_time_ms))+' · تأییدنشده</div>').join(''):'<div class="yk-row">چرخش معناداری در مسیر میانه تشخیص داده نشد.</div>';
 textBox.innerHTML='<div class="yk-row"><b>'+esc(layer.label||frame)+'</b> · تاریخچه واقعی '+history.length+' کندل · مبدأ '+fmt(originPrice)+' ('+esc(fmtTime(originTime))+') · مقصد میانه '+fmt(last.q50)+' ('+esc(fmtTime(last.event_time_ms))+')</div>'+turnHtml+points;
});
$('ykPathStatus').textContent='نمودارهای بزرگ با زوم ۱ تا ۵ برابر برای '+esc(map.symbol||'جفت‌ارز انتخاب‌شده')+'؛ D1 موج بزرگ، H4 موج متوسط و M15/M5 ریزموج زیر ۳۰ دقیقه‌اند. پیکان‌ها مسیر میانه آینده و لوزی‌ها نامزد چرخش‌اند؛ این‌ها ساختار موج‌مانند پژوهشی‌اند، نه شمارش قطعی الیوت. بازه‌ها کالیبره‌نشده‌اند.';
}
async function refreshYkForecastLedger(){
 const target=$('ykForecastLedger');if(!target)return;
 try{
  const r=await fetch(apiUrl('/api/yk65/forecasts?limit=100'),{cache:'no-store'}),d=await r.json();
  if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));
  if(!d.count){target.innerHTML='<div class="yk-row">هنوز پیش‌بینی عددی در دفتر YK65 ثبت نشده است.</div>';return;}
  target.innerHTML=(d.items||[]).map(item=>{
   const high=item.forecast?.future_high||{},low=item.forecast?.future_low||{},hp=high.price_quantiles||{},lp=low.price_quantiles||{},ht=high.time_to_extreme_bars_quantiles||{},lt=low.time_to_extreme_bars_quantiles||{},v=item.result_validation||{},m=v.metrics||{},hm=m.future_high||{},lm=m.future_low||{};
   const result=item.outcome?'<div class="yk-row">نتیجه واقعی سقف '+fmt(item.outcome.future_high.price)+' · خطای قیمت '+fmt(hm.absolute_price_error_pips)+' پیپ · خطای زمان '+fmt(hm.absolute_time_error_bars)+' کندل</div><div class="yk-row">نتیجه واقعی کف '+fmt(item.outcome.future_low.price)+' · خطای قیمت '+fmt(lm.absolute_price_error_pips)+' پیپ · خطای زمان '+fmt(lm.absolute_time_error_bars)+' کندل</div>':'<div class="yk-row">پنجره آینده هنوز کامل نشده است؛ نتیجه ثبت نمی‌شود.</div><button type="button" data-yk-validate="'+esc(item.forecast_id)+'">اعتبارسنجی پس از بسته‌شدن افق</button>';
   return '<div class="yk-row"><b>'+esc(item.forecast_id)+'</b><br>'+esc(new Date(item.issued_at_ms).toLocaleString('fa-IR'))+' · '+esc(item.symbol)+' · '+esc(item.timeframe)+' · '+esc(item.horizon)+'<br>سقف q50: '+fmt(hp.q50)+' · زمان میانه: '+esc(ht.q50??'—')+' کندل<br>کف q50: '+fmt(lp.q50)+' · زمان میانه: '+esc(lt.q50??'—')+' کندل<br>هش داده: '+esc(item.data_sha256)+'<br>'+result+'<br>IMMUTABLE · RESEARCH ONLY · NOT VALIDATED</div>';
  }).join('');
 }catch(e){target.innerHTML='<div class="yk-row">خطا در دفتر پیش‌بینی: '+esc(e.message)+'</div>';}
}
async function createYkForecast(){
 const button=$('ykCreateForecast'),msg=$('ykForecastMessage');if(!button||button.disabled)return;
 button.disabled=true;const symbol=$('ykSymbol').value,horizon=$('ykHorizon').value;msg.textContent='در حال ثبت پیش‌بینی '+symbol+' · '+horizon+' از داده بسته‌شده…';
 try{
  const r=await fetch(apiUrl('/api/yk65/forecasts/first-slice?symbol='+encodeURIComponent(symbol)+'&horizon='+encodeURIComponent(horizon)+'&horizon_steps=12'),{method:'POST',cache:'no-store'}),d=await r.json();
  if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));
  const hp=d.forecast?.future_high?.price_quantiles||{},lp=d.forecast?.future_low?.price_quantiles||{};
  msg.textContent='ثبت شد · '+(d.forecast_record?.forecast_id||'')+' · سقف q50 '+fmt(hp.q50)+' · کف q50 '+fmt(lp.q50)+' · پژوهشی و تأییدنشده';
  await refreshYkForecastLedger();
 }catch(e){msg.textContent='ثبت انجام نشد: '+e.message+'؛ در نبود داده معتبر، YK65 در حالت انتظار می‌ماند.';}
 finally{button.disabled=false;}
}
async function load(){const symbol=$('ykSymbol').value,horizon=$('ykHorizon').value;$('ykStatus').textContent='در حال اجرای هشت موتور YK65…';try{const r=await fetch(apiUrl('/api/yk65/research-engines?symbol='+symbol+'&horizon='+horizon),{cache:'no-store'});const d=await r.json();if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));const items=(d.outputs||[]).filter(x=>x.symbol===symbol&&x.horizon===horizon);const get=id=>items.find(x=>x.engine_id===id)||{};const e2=get('E2'),e3=get('E3'),e4=get('E4'),e6=get('E6'),sig=e6.numeric_signal||{};$('ykStatus').textContent='وضعیت داده: '+d.state+' · '+symbol+' · '+horizon+' · '+items.length+' خروجی موتور';$('ykSignal').innerHTML=[['جهت',sig.side||'WAIT'],['قیمت مبنا',fmt(sig.entry_reference)],['قیمت هدف',fmt(sig.target_price)],['حد حفاظتی پژوهشی',fmt(sig.protective_boundary)],['تغییر مورد انتظار',sig.expected_change_percent==null?'—':Number(sig.expected_change_percent).toFixed(4)+'%'],['افق',String(sig.forecast_horizon_bars||'—')+' کندل · '+(sig.forecast_horizon_timeframe||'—')]].map(x=>'<div class="yk-metric"><small>'+x[0]+'</small><strong>'+esc(x[1])+'</strong></div>').join('');renderWave(e2.chart_series,e2.wave_state);renderWavelet(e3.wavelet,e3.chart_series);renderFuture((e6.probabilistic_price_path||{}).path_quantiles);renderMultiLayer(e6.multilayer_future_path);const z=e4.turning_point_candidates||{};$('ykTurning').innerHTML='<div class="yk-row">ناحیه مرجع سقف: '+fmt(z.top_price_zone?.lower)+' تا '+fmt(z.top_price_zone?.upper)+' · '+esc(z.price_zone_status||'')+'</div><div class="yk-row">ناحیه مرجع کف: '+fmt(z.bottom_price_zone?.lower)+' تا '+fmt(z.bottom_price_zone?.upper)+' · زمان چرخش: '+esc(z.time_estimation_status||'برآورد نشده')+'</div>';$('ykEngines').innerHTML=items.map(x=>'<div class="yk-row"><b>'+esc(x.engine_id)+' · '+esc(x.engine_name)+'</b><br>'+esc(x.state)+' · '+esc(x.scientific_status)+' · '+esc(x.reason||'محاسبه شد')+'</div>').join('');}catch(e){$('ykStatus').textContent='خطا در دریافت خروجی: '+e.message;$('ykSignal').innerHTML='<div class="yk-metric">WAIT · داده معتبر در دسترس نیست</div>';}}
document.querySelectorAll('[data-yk-subpage]').forEach(button=>button.addEventListener('click',()=>{const wave=button.dataset.ykSubpage==='wave-lab';$('ykOverview').hidden=wave;$('ykOverview2').hidden=wave;$('ykWaveLab').hidden=!wave;document.querySelectorAll('[data-yk-subpage]').forEach(x=>x.classList.toggle('active',x===button));}));
$('ykRefresh').addEventListener('click',load);$('ykSymbol').addEventListener('change',load);$('ykHorizon').addEventListener('change',load);load();refreshYkForecastLedger();
$('ykCreateForecast').addEventListener('click',createYkForecast);
$('ykForecastLedger').addEventListener('click',async event=>{
 const button=event.target.closest('[data-yk-validate]');if(!button||button.disabled)return;
 button.disabled=true;button.textContent='در حال بررسی…';
 try{const id=button.getAttribute('data-yk-validate'),r=await fetch(apiUrl('/api/yk65/forecasts/'+encodeURIComponent(id)+'/validate'),{method:'POST',cache:'no-store'}),d=await r.json();if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));await refreshYkForecastLedger();}
 catch(e){button.disabled=false;button.textContent='اعتبارسنجی ممکن نشد: '+e.message;}
});
})();