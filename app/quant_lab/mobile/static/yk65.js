(function(){'use strict';
const $=id=>document.getElementById(id);
const fmt=x=>Number.isFinite(Number(x))?Number(x).toFixed(5):'—';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function lineSvg(values,w=700,h=230,pad=24){const xs=values.map(Number).filter(Number.isFinite);if(xs.length<2)return '<text x="350" y="115" fill="#a8bbd2" text-anchor="middle">داده کافی نیست</text>';const lo=Math.min(...xs),hi=Math.max(...xs),span=hi-lo||1;const pts=xs.map((v,i)=>(pad+i*(w-2*pad)/(xs.length-1))+','+(h-pad-(v-lo)*(h-2*pad)/span)).join(' ');return '<path d="M'+pts.replace(/ /g,' L')+'" fill="none" stroke="#55c8ff" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>';}
function renderWave(rows,wave){
 const data=(rows||[]).filter(r=>Number.isFinite(Number(r.close))&&Number(r.close)>0&&Number.isFinite(Number(r.ts))).sort((a,b)=>Number(a.ts)-Number(b.ts)).slice(-90);
 const svg=$('ykWaveChart'),label=$('ykWaveText'),W=700,H=230,left=82,right=18,top=18,bottom=188;
 if(data.length<2){svg.innerHTML='<text x="350" y="115" fill="#e9bc48" text-anchor="middle">داده واقعی کافی نیست</text>';label.textContent='برای نمودار قیمت‌دار، دست‌کم دو کندل بسته‌شده با زمان معتبر لازم است.';return;}
 const lows=data.map(r=>Number.isFinite(Number(r.low))?Number(r.low):Number(r.close)), highs=data.map(r=>Number.isFinite(Number(r.high))?Number(r.high):Number(r.close));
 const lo=Math.min(...lows),hi=Math.max(...highs),pad=(hi-lo||Math.max(Math.abs(hi)*0.00015,0.00001))*0.08,min=lo-pad,max=hi+pad,span=max-min;
 const X=i=>left+(i+.5)*(W-left-right)/data.length,Y=v=>bottom-(v-min)*(bottom-top)/span,step=(W-left-right)/data.length,body=Math.max(2,Math.min(7,step*.58));
 const parts=['<rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 for(let g=0;g<=4;g++){const p=max-(max-min)*g/4,y=top+(bottom-top)*g/4;parts.push('<path d="M'+left+' '+y+'H'+(W-right)+'" stroke="#29415d" stroke-dasharray="3 5"/><text x="'+(left-8)+'" y="'+(y+3)+'" fill="#9ab0c8" font-size="10" text-anchor="end">'+fmt(p)+'</text>');}
 parts.push('<text x="12" y="13" fill="#b5c6d9" font-size="10">قیمت</text>');
 data.forEach((r,i)=>{const o=Number.isFinite(Number(r.open))?Number(r.open):Number(r.close),c=Number(r.close),h=Number.isFinite(Number(r.high))?Number(r.high):Math.max(o,c),l=Number.isFinite(Number(r.low))?Number(r.low):Math.min(o,c),up=c>=o,color=up?'#49d6a0':'#ff7887',x=X(i);parts.push('<line x1="'+x+'" x2="'+x+'" y1="'+Y(h)+'" y2="'+Y(l)+'" stroke="'+color+'" stroke-width="1.2"/><rect x="'+(x-body/2)+'" y="'+Math.min(Y(o),Y(c))+'" width="'+body+'" height="'+Math.max(1.5,Math.abs(Y(o)-Y(c)))+'" rx=".7" fill="'+color+'"/>');});
 // Historical swing structure: confirmed local extrema from closed candles only.
 const candidates=[];for(let i=3;i<data.length-3;i++){const h=highs[i],l=lows[i],isHigh=highs.slice(i-3,i).every(v=>h>=v)&&highs.slice(i+1,i+4).every(v=>h>=v),isLow=lows.slice(i-3,i).every(v=>l<=v)&&lows.slice(i+1,i+4).every(v=>l<=v);if(isHigh!==isLow)candidates.push({i,v:isHigh?h:l,k:isHigh?'H':'L'});}
 // Collapse consecutive same-side extrema to the more extreme pivot.
 const alternating=[];candidates.forEach(p=>{const last=alternating[alternating.length-1];if(!last||last.k!==p.k)alternating.push(p);else if((p.k==='H'&&p.v>last.v)||(p.k==='L'&&p.v<last.v))alternating[alternating.length-1]=p;});
 // Adaptive swing floor: ignore small candle noise and require a minimum bar separation.
 const ranges=data.map((r,i)=>Math.max(highs[i]-lows[i],Math.abs(Number(r.close)-Number(r.open||r.close)))).filter(v=>Number.isFinite(v)&&v>0).sort((a,b)=>a-b);
 const medianRange=ranges.length?ranges[Math.floor(ranges.length/2)]:0;
 const swingFloor=Math.max(medianRange*3,(hi-lo)*0.035,Math.abs(Number(data[data.length-1].close))*0.00004);
 const pivots=[];alternating.forEach(p=>{const last=pivots[pivots.length-1];if(!last||(p.i-last.i>=3&&Math.abs(p.v-last.v)>=swingFloor))pivots.push(p);});
 // Draw actual price swings as connected, directional legs; labels describe direction, not a validated Elliott count.
 parts.push('<defs><marker id="ykHistArrow" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 L0 8 L9 4 z" fill="#f3c66b"/></marker></defs>');
 for(let n=0;n<pivots.length-1;n++){const a=pivots[n],b=pivots[n+1],up=b.v>a.v,x1=X(a.i),y1=Y(a.v),x2=X(b.i),y2=Y(b.v),mx=(x1+x2)/2,my=(y1+y2)/2+(up?-10:16);parts.push('<line x1="'+x1+'" y1="'+y1+'" x2="'+x2+'" y2="'+y2+'" stroke="#f3c66b" stroke-width="2.8" stroke-linecap="round" marker-end="url(#ykHistArrow)"/><text x="'+mx+'" y="'+my+'" fill="#f3c66b" font-size="10" font-weight="700" text-anchor="middle">'+(up?'موج صعودی':'موج نزولی')+'</text>');}
 pivots.forEach(p=>{const x=X(p.i),y=Y(p.v),dy=p.k==='H'?-10:14;parts.push('<circle cx="'+x+'" cy="'+y+'" r="4" fill="#f3c66b" stroke="#091726" stroke-width="1.5"/><text x="'+x+'" y="'+(y+dy)+'" fill="#f3c66b" font-size="10" font-weight="700" text-anchor="middle">'+(p.k==='H'?'قله':'دره')+'</text>');});
 const ticks=[0,Math.floor((data.length-1)/2),data.length-1];ticks.forEach((i,j)=>{const d=new Date(Number(data[i].ts)),t=d.toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});parts.push('<text x="'+X(i)+'" y="208" fill="#9ab0c8" font-size="9" text-anchor="'+(j===0?'start':j===2?'end':'middle')+'">'+esc(t)+'</text>');});
 parts.push('<text x="'+(W-right)+'" y="225" fill="#b5c6d9" font-size="9" text-anchor="end">کندل‌های بسته‌شده · خطوط و پیکان‌ها = موج‌های تاریخیِ فیلترشده</text>');
 svg.innerHTML=parts.join('');
 const last=data[data.length-1];label.textContent='نمودار کندلی OHLC واقعی با محور قیمت و زمان · '+data.length+' کندل · قیمت آخر '+fmt(last.close)+' · '+pivots.length+' پیوت موجی فیلترشده · حداقل دامنه '+fmt(swingFloor)+(wave?' · جهت '+wave.direction+' · حرکت ۵ کندلی '+Number(wave.five_bar_log_move).toFixed(6)+' · حرکت ۲۰ کندلی '+Number(wave.twenty_bar_log_move).toFixed(6):'')+'؛ پیوت‌ها فقط از تاریخچه بسته‌شده استخراج شده‌اند.';
}
function medianWaveletInterval(returns){const xs=(returns||[]).map(r=>Number(r.dt)).filter(x=>Number.isFinite(x)&&x>0).sort((a,b)=>a-b);return xs.length?xs[Math.floor(xs.length/2)]:0;}
function renderWavelet(w,chartRows){
 const energy=(w||{}).detail_energy||{},keys=[1,2,4,8],valid=(chartRows||[]).filter(r=>Number.isFinite(Number(r.close))&&Number(r.close)>0&&Number.isFinite(Number(r.ts))).sort((a,b)=>Number(a.ts)-Number(b.ts)).slice(-128);
 const svg=$('ykWaveletChart'),label=$('ykWaveletText'),W=900,H=650,left=92,right=24,top=14,priceLane=150,detailLane=112;
 svg.setAttribute('viewBox','0 0 '+W+' '+H);
 if(valid.length<3||!(w||{}).transform){svg.innerHTML='<text x="450" y="250" fill="#e9bc48" text-anchor="middle">داده معتبر موجک در دسترس نیست</text>';label.textContent='برای نمودار قیمت‌دار موجک، دست‌کم سه کندل واقعی با زمان معتبر و خروجی تبدیل Haar لازم است.';return;}
 const minPrice=Math.min(...valid.map(r=>Number.isFinite(Number(r.low))?Number(r.low):Number(r.close))),maxPrice=Math.max(...valid.map(r=>Number.isFinite(Number(r.high))?Number(r.high):Number(r.close)));
 const pricePad=(maxPrice-minPrice||Math.max(Math.abs(maxPrice)*0.0001,0.00001))*0.08,pLo=minPrice-pricePad,pHi=maxPrice+pricePad;
 const t0=Number(valid[0].ts),t1=Number(valid[valid.length-1].ts),tSpan=t1-t0;
 const xTime=ts=>left+(tSpan>0?(Number(ts)-t0)/tSpan:0.5)*(W-left-right);
 const yPrice=p=>top+priceLane-22-((p-pLo)/(pHi-pLo))*(priceLane-42);
 const parts=['<rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 // Price reference panel: real completed close prices, with high/low envelope.
 const pTop=top,pBottom=top+priceLane-22;
 parts.push('<rect x="8" y="'+pTop+'" width="884" height="'+(priceLane-6)+'" rx="8" fill="#0a192a" stroke="#29415d"/>');
 for(let g=0;g<=4;g++){const value=pHi-(pHi-pLo)*g/4,y=yPrice(value);parts.push('<path d="M'+left+' '+y+'H'+(W-right)+'" stroke="#29415d" stroke-dasharray="3 5"/><text x="'+(left-8)+'" y="'+(y+3)+'" fill="#9ab0c8" font-size="10" text-anchor="end">'+fmt(value)+'</text>');}
 const pricePts=valid.map(r=>xTime(r.ts)+','+yPrice(Number(r.close))).join(' ');
 parts.push('<polyline points="'+pricePts+'" fill="none" stroke="#49d6a0" stroke-width="2.2" stroke-linejoin="round"/>');
 valid.forEach(r=>{const x=xTime(r.ts),c=Number(r.close);parts.push('<circle cx="'+x+'" cy="'+yPrice(c)+'" r="1.8" fill="#d9f7e9"/>');});
 const last=valid[valid.length-1],lastX=xTime(last.ts),lastY=yPrice(Number(last.close));
 parts.push('<circle cx="'+lastX+'" cy="'+lastY+'" r="4" fill="#f3c66b"/><text x="18" y="'+(pTop+18)+'" fill="#eaf4ff" font-size="12" font-weight="700">قیمت واقعی · Close</text><text x="'+(W-right-2)+'" y="'+(lastY-8)+'" fill="#f3c66b" font-size="10" text-anchor="end">'+fmt(last.close)+'</text>');
 // Time ticks are shared by the real-price panel and each Haar detail scale.
 const tickIndices=[0,Math.floor((valid.length-1)/2),valid.length-1];
 const timeLabel=ts=>new Date(Number(ts)).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
 tickIndices.forEach((i,j)=>{const x=xTime(valid[i].ts),anchor=j===0?'start':j===2?'end':'middle',t=esc(timeLabel(valid[i].ts));parts.push('<text x="'+x+'" y="'+(pTop+priceLane-10)+'" fill="#9ab0c8" font-size="9" text-anchor="'+anchor+'">'+t+'</text>');});
 const returns=[];for(let i=1;i<valid.length;i++){const a=Number(valid[i-1].close),b=Number(valid[i].close),dt=Number(valid[i].ts)-Number(valid[i-1].ts);if(a>0&&b>0&&dt>0)returns.push({value:Math.log(b/a),ts:Number(valid[i].ts),dt});}
 const barMs=medianWaveletInterval(returns);
 const eligible=keys.filter(scale=>barMs>0&&(2*scale*barMs)<30*60*1000);
 const shown=eligible.length?eligible:keys.filter(scale=>barMs>0&&(2*scale*barMs)<=30*60*1000);
 shown.forEach((scale,idx)=>{
  const block=2*scale,start=returns.length-(Math.floor(returns.length/block)*block),coeff=[];
  for(let offset=start;offset+block<=returns.length;offset+=block){
   const window=returns.slice(offset,offset+block),leftBlock=window.slice(0,scale),rightBlock=window.slice(scale);
   if(leftBlock.length!==scale||rightBlock.length!==scale)continue;
   const duration=window.reduce((sum,p)=>sum+p.dt,0);
   if(!(duration<30*60*1000))continue;
   const mean=a=>a.reduce((sum,p)=>sum+p.value,0)/a.length;
   coeff.push({value:(mean(leftBlock)-mean(rightBlock))/Math.sqrt(2),ts:rightBlock[rightBlock.length-1].ts,duration});
  }
  const y0=top+priceLane+idx*detailLane,mid=y0+53;
  parts.push('<rect x="8" y="'+y0+'" width="884" height="104" rx="8" fill="'+(idx%2?'#0c1d30':'#0a192a')+'" stroke="#29415d"/>');
  const approxMinutes=2*scale*barMs/60000;
  parts.push('<text x="18" y="'+(y0+16)+'" fill="#eaf4ff" font-size="11" font-weight="700">Haar · مقیاس '+scale+' · پنجره تقریبی '+approxMinutes.toFixed(1)+' دقیقه</text>');
  if(coeff.length<2){parts.push('<text x="450" y="'+(mid+4)+'" fill="#e9bc48" text-anchor="middle">تاریخچه کافی با پنجره زیر ۳۰ دقیقه نیست</text>');return;}
  const maxAbs=Math.max(...coeff.map(p=>Math.abs(p.value)),1e-12),x0=left,x1=W-right,Y=v=>mid-(v/maxAbs)*29;
  parts.push('<path d="M'+x0+' '+mid+'H'+x1+'" stroke="#7890aa" stroke-dasharray="3 4"/>');
  const pts=coeff.map(p=>xTime(p.ts)+','+Y(p.value)).join(' ');
  parts.push('<polyline points="'+pts+'" fill="none" stroke="#55c8ff" stroke-width="1.8" stroke-linejoin="round"/>');
  coeff.forEach(p=>{const x=xTime(p.ts),y=Y(p.value);parts.push('<circle cx="'+x+'" cy="'+y+'" r="2" fill="#8de8d0"/>');});
  parts.push('<text x="'+(W-right-2)+'" y="'+(y0+31)+'" fill="#8fa9c4" font-size="9" text-anchor="end">ضریب جزئیات (بازده لگاریتمی، بدون واحد قیمت)</text>');
 });
 if(!shown.length)parts.push('<text x="450" y="'+(top+priceLane+30)+'" fill="#e9bc48" text-anchor="middle">تایم‌فریم داده برای موجک زیر ۳۰ دقیقه مناسب نیست؛ فقط نمودار قیمت نمایش داده شد.</text>');
 svg.innerHTML=parts.join('');
 label.textContent='بالا: مسیر قیمت Close واقعی با محور عمودی قیمت و محور افقی زمان. پایین: فقط ضرایب Haar با پنجره زمانی واقعی کمتر از ۳۰ دقیقه نمایش داده می‌شوند؛ مقیاس‌های بزرگ‌تر حذف می‌شوند. انرژی موتور: '+keys.map(k=>'S'+k+' '+(Number.isFinite(Number(energy['scale_'+k]))?Number(energy['scale_'+k]).toExponential(2):'—')).join(' · ')+'. ضرایب موجک بدون واحد قیمت‌اند و با نمودار قیمت اشتباه گرفته نمی‌شوند؛ خروجی پژوهشی و اعتبارسنجی‌نشده است.';
}
function renderFuture(path){const rows=(path||[]).filter(x=>Number.isFinite(Number(x.q50)));if(!rows.length){$('ykFutureChart').innerHTML='';$('ykFutureText').innerHTML='<div class="yk-row">مسیر آینده در دسترس نیست.</div>';return;}const lo=Math.min(...rows.map(x=>Number(x.q05))),hi=Math.max(...rows.map(x=>Number(x.q95))),span=hi-lo||1;const y=v=>220-((v-lo)/span)*185;const x=i=>30+i*640/Math.max(1,rows.length-1);const upper=rows.map((r,i)=>x(i)+','+y(Number(r.q95))).join(' '),lower=rows.slice().reverse().map((r,j)=>{const i=rows.length-1-j;return x(i)+','+y(Number(r.q05));}).join(' '),median=rows.map((r,i)=>x(i)+','+y(Number(r.q50))).join(' ');$('ykFutureChart').innerHTML='<polygon points="'+upper+' '+lower+'" fill="#5ca9ff" opacity=".18"/><polyline points="'+median+'" fill="none" stroke="#49d6a0" stroke-width="3"/><text x="30" y="18" fill="#a8bbd2">q05–q95 · مسیر میانه q50</text>';$('ykFutureText').innerHTML='<div class="yk-row">قیمت میانه افق: '+fmt(rows[rows.length-1].q50)+' · بازه q05–q95: '+fmt(rows[rows.length-1].q05)+' تا '+fmt(rows[rows.length-1].q95)+'</div><div class="yk-row">این بازه از بازنمونه‌گیری بلوکی بازده‌های OHLC گذشته ساخته شده؛ کالیبره نشده و احتمال واقعی یا توزیع نقاط برگشت نیست.</div>';}
function renderMultiLayer(map,historyRows){
const frames=['D1','H4','M15','M5'];
if(!map||!Array.isArray(map.layers)){ $('ykPathStatus').textContent='نقشه چندلایه در دسترس نیست.'; return; }
const layerByFrame=Object.fromEntries(map.layers.map(x=>[x.frame,x]));
const cleanHistory=(historyRows||[]).filter(r=>Number.isFinite(Number(r.close))&&Number(r.close)>0&&Number.isFinite(Number(r.ts))).sort((a,b)=>Number(a.ts)-Number(b.ts)).slice(-90);
const median=(xs)=>{if(!xs.length)return 0;const z=xs.slice().sort((a,b)=>a-b);return z[Math.floor(z.length/2)];};
const histSteps=cleanHistory.slice(1).map((r,i)=>Number(r.ts)-Number(cleanHistory[i].ts)).filter(x=>x>0);
const histInterval=median(histSteps);
const frameMs={D1:86400000,H4:14400000,M15:900000,M5:300000};
frames.forEach(frame=>{
 const layer=layerByFrame[frame]||{}, rows=Array.isArray(layer.points)?layer.points:[];
 const chart=$('ykPath'+frame), textBox=$('ykPath'+frame+'Text');
 if(!chart||!textBox)return;
 if(!rows.length){chart.innerHTML='<text x="350" y="115" fill="#a8bdd2" text-anchor="middle">داده معتبر '+frame+' موجود نیست</text>';textBox.innerHTML='<div class="yk-row">WAIT · کندل بسته‌شده کافی نیست؛ مسیر پیش‌بینی ساخته نشد.</div>';return;}
 const points=rows.filter(r=>Number.isFinite(Number(r.q50))&&Number.isFinite(Number(r.event_time_ms))&&Number.isFinite(Number(r.q05))&&Number.isFinite(Number(r.q95)));
 if(!points.length){chart.innerHTML='<text x="350" y="115" fill="#e9bc48" text-anchor="middle">نقاط پیش‌بینی معتبر نیستند</text>';textBox.textContent='WAIT · داده قیمت یا زمان معتبر برای مسیر آینده وجود ندارد.';return;}
 // Attach historical candles only when their observed spacing matches this layer's timeframe.
 const historyMatches=cleanHistory.length>=3&&histInterval>0&&Math.abs(histInterval-frameMs[frame])/frameMs[frame]<=0.20;
 const history=historyMatches?cleanHistory:[];
 const originPrice=Number(layer.last_observed_close),originTime=Number(layer.last_observed_bar_ts_ms);
 const lastHist=history.length?history[history.length-1]:null;
 const startPrice=Number.isFinite(originPrice)&&originPrice>0?originPrice:(lastHist?Number(lastHist.close):NaN);
 const startTime=Number.isFinite(originTime)&&originTime>0?originTime:(lastHist?Number(lastHist.ts):NaN);
 const allPrices=points.flatMap(r=>[Number(r.q05),Number(r.q50),Number(r.q95)]);
 if(Number.isFinite(startPrice)&&startPrice>0)allPrices.push(startPrice);
 if(history.length)history.forEach(r=>allPrices.push(Number(r.close)));
 const lo=Math.min(...allPrices),hi=Math.max(...allPrices),pad=(hi-lo||Math.max(Math.abs(hi)*0.00015,0.00001))*0.10,min=lo-pad,max=hi+pad,span=max-min;
 const times=[...history.map(r=>Number(r.ts)),...points.map(r=>Number(r.event_time_ms))];
 if(Number.isFinite(startTime))times.push(startTime);
 const tMin=Math.min(...times),tMax=Math.max(...times),tSpan=tMax-tMin;
 const W=700,H=250,left=86,right=18,top=28,bottom=194;
 const xTime=t=>left+(tSpan>0?(Number(t)-tMin)/tSpan:0.5)*(W-left-right);
 const yPrice=p=>bottom-((Number(p)-min)/span)*(bottom-top);
 const parts=['<defs><marker id="ykArrow'+frame+'" markerWidth="14" markerHeight="14" refX="12" refY="5" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 L0 10 L13 5 z" fill="#49d6a0"/></marker><marker id="ykHistArrow'+frame+'" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 L0 8 L9 4 z" fill="#f3c66b"/></marker></defs><rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 for(let g=0;g<=4;g++){const value=max-(max-min)*g/4,y=top+(bottom-top)*g/4;parts.push('<path d="M'+left+' '+y+'H'+(W-right)+'" stroke="#29415d" stroke-dasharray="3 5"/><text x="'+(left-9)+'" y="'+(y+3)+'" fill="#a9bdd3" font-size="10" text-anchor="end">'+fmt(value)+'</text>');}
 parts.push('<text x="10" y="15" fill="#dbe8f6" font-size="10">قیمت</text>');
 if(history.length){
  const histPts=history.map(r=>xTime(r.ts)+','+yPrice(Number(r.close))).join(' ');
  parts.push('<polyline points="'+histPts+'" fill="none" stroke="#7c9bb8" stroke-width="1.8" opacity=".8" stroke-linejoin="round"/>');
  // Show historical direction arrows only on sufficiently separated, alternating extrema.
  const piv=[];for(let i=2;i<history.length-2;i++){const p=Number(history[i].close),before=Number(history[i-1].close),after=Number(history[i+1].close);if((p>=before&&p>after)||(p<=before&&p<after)){const k=p>=before&&p>after?'H':'L',last=piv[piv.length-1];if(!last||last.k!==k){if(!last||Math.abs(p-last.p)>=Math.max((hi-lo)*.025,Math.abs(p)*0.00002))piv.push({i,p,k});}else if((k==='H'&&p>last.p)||(k==='L'&&p<last.p))piv[piv.length-1]={i,p,k};}}
  for(let i=0;i<piv.length-1;i++){const a=piv[i],b=piv[i+1];parts.push('<line x1="'+xTime(history[a.i].ts)+'" y1="'+yPrice(a.p)+'" x2="'+xTime(history[b.i].ts)+'" y2="'+yPrice(b.p)+'" stroke="#f3c66b" stroke-width="2.4" marker-end="url(#ykHistArrow'+frame+')"/>');}
 }
 if(points.length>1){const upper=points.map(r=>xTime(r.event_time_ms)+','+yPrice(Number(r.q95))).join(' '),lower=points.slice().reverse().map(r=>xTime(r.event_time_ms)+','+yPrice(Number(r.q05))).join(' ');parts.push('<polygon points="'+upper+' '+lower+'" fill="#5ca9ff" opacity=".13"/>');}
 const xy=[...(Number.isFinite(startPrice)&&startPrice>0&&Number.isFinite(startTime)?[{t:startTime,p:startPrice,origin:true}]:[]),...points.map(r=>({t:Number(r.event_time_ms),p:Number(r.q50),row:r}))];
 for(let i=0;i<xy.length-1;i++){const a=xy[i],b=xy[i+1];parts.push('<line x1="'+xTime(a.t)+'" y1="'+yPrice(a.p)+'" x2="'+xTime(b.t)+'" y2="'+yPrice(b.p)+'" stroke="#49d6a0" stroke-width="3.6" stroke-linecap="round" marker-end="url(#ykArrow'+frame+')"/>');}
 xy.forEach((p,i)=>{const xx=xTime(p.t),yy=yPrice(p.p);if(p.origin){parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="5" fill="#f3c66b" stroke="#091726" stroke-width="2"/><text x="'+(xx+7)+'" y="'+(yy-10)+'" fill="#f3c66b" font-size="10">اتصال تاریخچه به پیش‌بینی</text>');}else if(i===xy.length-1){parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="5" fill="#49d6a0" stroke="#091726" stroke-width="2"/><text x="'+(xx-7)+'" y="'+(yy-11)+'" fill="#8de8d0" font-size="10" text-anchor="end">مقصد</text>');}else{parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="2.5" fill="#d5f7e9"/>');}});
 const turns=Array.isArray(layer.turning_candidates)?layer.turning_candidates:[];turns.forEach((turn,index)=>{const xx=xTime(turn.event_time_ms),yy=yPrice(turn.price_q50),isHigh=String(turn.candidate_type).includes('HIGH'),label=(isHigh?'قله':'دره')+' '+(index+1);parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="5" fill="#f3c66b" stroke="#091726" stroke-width="1.5"/><text x="'+xx+'" y="'+(yy+(isHigh?-12:18))+'" fill="#f3c66b" font-size="10" text-anchor="middle">'+label+'</text>');});
 const timeLabel=ms=>{try{return new Date(Number(ms)).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});}catch(_){return '—';}};
 [tMin,(tMin+tMax)/2,tMax].forEach((t,j)=>{const anchor=j===0?'start':j===2?'end':'middle';parts.push('<text x="'+xTime(t)+'" y="216" fill="#a9bdd3" font-size="9" text-anchor="'+anchor+'">'+esc(timeLabel(t))+'</text>');});
 parts.push('<text x="'+left+'" y="239" fill="#8fa9c4" font-size="9">تاریخچه فقط در صورت تطبیق تایم‌فریم · سپس اتصال مستقیم قیمت واقعی به مسیر پیش‌بینی</text>');
 chart.setAttribute('viewBox','0 0 '+W+' '+H);chart.innerHTML=parts.join('');
 const fmtTime=t=>{try{return new Date(Number(t)).toLocaleString('fa-IR',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});}catch(_){return '—';}};
 const last=points[points.length-1],pointsHtml=points.map((r,i)=>'<div class="yk-row">نقطه '+(i+1)+' · قیمت میانه '+fmt(r.q50)+' · زمان '+esc(fmtTime(r.event_time_ms))+' · بازه عدم‌قطعیت '+fmt(r.q05)+' تا '+fmt(r.q95)+'</div>').join('');
 const turnHtml=turns.length?turns.map(t=>'<div class="yk-row">چرخش احتمالی مسیر · '+esc(t.candidate_type==='PROJECTED_HIGH_CANDIDATE'?'قله پیش‌بینی‌شده':'دره پیش‌بینی‌شده')+' · '+fmt(t.price_q50)+' · '+esc(fmtTime(t.event_time_ms))+' · تأییدنشده</div>').join(''):'<div class="yk-row">در خط میانهٔ فعلی، چرخش قابل‌تشخیص وجود ندارد؛ موج برگشتی ساختگی اضافه نشد.</div>';
 textBox.innerHTML='<div class="yk-row"><b>'+esc(layer.label||frame)+'</b> · '+(history.length?'تاریخچه OHLC متصل':'تاریخچه این تایم‌فریم در ورودی موجود نیست')+' · مبدأ '+fmt(startPrice)+' ('+esc(fmtTime(startTime))+') · مقصد '+fmt(last.q50)+' ('+esc(fmtTime(last.event_time_ms))+')</div>'+turnHtml+pointsHtml;
});
$('ykPathStatus').textContent='نمودارهای YK65: تاریخچه واقعی فقط در تایم‌فریم منطبق نمایش داده می‌شود و از آخرین قیمت بسته‌شده به مسیر آینده پیکان‌دار وصل می‌شود؛ سایر لایه‌ها بدون جعل تاریخچه نمایش داده می‌شوند. شمارش الیوت تأییدشده نیست.';
}
async function refreshYkForecastLedger(){
 const target=$('ykForecastLedger');if(!target)return;
 try{
  const r=await fetch('/api/yk65/forecasts?limit=100',{cache:'no-store'}),d=await r.json();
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
  const r=await fetch('/api/yk65/forecasts/first-slice?symbol='+encodeURIComponent(symbol)+'&horizon='+encodeURIComponent(horizon)+'&horizon_steps=12',{method:'POST',cache:'no-store'}),d=await r.json();
  if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));
  const hp=d.forecast?.future_high?.price_quantiles||{},lp=d.forecast?.future_low?.price_quantiles||{};
  msg.textContent='ثبت شد · '+(d.forecast_record?.forecast_id||'')+' · سقف q50 '+fmt(hp.q50)+' · کف q50 '+fmt(lp.q50)+' · پژوهشی و تأییدنشده';
  await refreshYkForecastLedger();
 }catch(e){msg.textContent='ثبت انجام نشد: '+e.message+'؛ در نبود داده معتبر، YK65 در حالت انتظار می‌ماند.';}
 finally{button.disabled=false;}
}
async function load(){const symbol=$('ykSymbol').value,horizon=$('ykHorizon').value;$('ykStatus').textContent='در حال اجرای هشت موتور YK65…';try{const r=await fetch('/api/yk65/research-engines?symbol='+symbol+'&horizon='+horizon,{cache:'no-store'});const d=await r.json();if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));const items=(d.outputs||[]).filter(x=>x.symbol===symbol&&x.horizon===horizon);const get=id=>items.find(x=>x.engine_id===id)||{};const e2=get('E2'),e3=get('E3'),e4=get('E4'),e6=get('E6'),sig=e6.numeric_signal||{};$('ykStatus').textContent='وضعیت داده: '+d.state+' · '+symbol+' · '+horizon+' · '+items.length+' خروجی موتور';$('ykSignal').innerHTML=[['جهت',sig.side||'WAIT'],['قیمت مبنا',fmt(sig.entry_reference)],['قیمت هدف',fmt(sig.target_price)],['حد حفاظتی پژوهشی',fmt(sig.protective_boundary)],['تغییر مورد انتظار',sig.expected_change_percent==null?'—':Number(sig.expected_change_percent).toFixed(4)+'%'],['افق',String(sig.forecast_horizon_bars||'—')+' کندل · '+(sig.forecast_horizon_timeframe||'—')]].map(x=>'<div class="yk-metric"><small>'+x[0]+'</small><strong>'+esc(x[1])+'</strong></div>').join('');renderWave(e2.chart_series,e2.wave_state);renderWavelet(e3.wavelet,e3.chart_series);renderFuture((e6.probabilistic_price_path||{}).path_quantiles);renderMultiLayer(e6.multilayer_future_path,e2.chart_series);const z=e4.turning_point_candidates||{};$('ykTurning').innerHTML='<div class="yk-row">ناحیه مرجع سقف: '+fmt(z.top_price_zone?.lower)+' تا '+fmt(z.top_price_zone?.upper)+' · '+esc(z.price_zone_status||'')+'</div><div class="yk-row">ناحیه مرجع کف: '+fmt(z.bottom_price_zone?.lower)+' تا '+fmt(z.bottom_price_zone?.upper)+' · زمان چرخش: '+esc(z.time_estimation_status||'برآورد نشده')+'</div>';$('ykEngines').innerHTML=items.map(x=>'<div class="yk-row"><b>'+esc(x.engine_id)+' · '+esc(x.engine_name)+'</b><br>'+esc(x.state)+' · '+esc(x.scientific_status)+' · '+esc(x.reason||'محاسبه شد')+'</div>').join('');}catch(e){$('ykStatus').textContent='خطا در دریافت خروجی: '+e.message;$('ykSignal').innerHTML='<div class="yk-metric">WAIT · داده معتبر در دسترس نیست</div>';}}
document.querySelectorAll('[data-yk-subpage]').forEach(button=>button.addEventListener('click',()=>{const wave=button.dataset.ykSubpage==='wave-lab';$('ykOverview').hidden=wave;$('ykOverview2').hidden=wave;$('ykWaveLab').hidden=!wave;document.querySelectorAll('[data-yk-subpage]').forEach(x=>x.classList.toggle('active',x===button));}));
$('ykRefresh').addEventListener('click',load);$('ykSymbol').addEventListener('change',load);$('ykHorizon').addEventListener('change',load);load();refreshYkForecastLedger();
$('ykCreateForecast').addEventListener('click',createYkForecast);
$('ykForecastLedger').addEventListener('click',async event=>{
 const button=event.target.closest('[data-yk-validate]');if(!button||button.disabled)return;
 button.disabled=true;button.textContent='در حال بررسی…';
 try{const id=button.getAttribute('data-yk-validate'),r=await fetch('/api/yk65/forecasts/'+encodeURIComponent(id)+'/validate',{method:'POST',cache:'no-store'}),d=await r.json();if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));await refreshYkForecastLedger();}
 catch(e){button.disabled=false;button.textContent='اعتبارسنجی ممکن نشد: '+e.message;}
});
})();