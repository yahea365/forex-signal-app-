(function(){'use strict';
const $=id=>document.getElementById(id);
const fmt=x=>Number.isFinite(Number(x))?Number(x).toFixed(5):'—';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

function elliottLabel(i){return i<5?String(i+1):['A','B','C'][i-5]||String(i+1);}
function swingPivots(highs,lows,minSwing,radius=3){
 const raw=[];for(let i=radius;i<highs.length-radius;i++){
  const h=Number(highs[i]),l=Number(lows[i]);
  const isHigh=highs.slice(i-radius,i).every(v=>h>=Number(v))&&highs.slice(i+1,i+radius+1).every(v=>h>=Number(v));
  const isLow=lows.slice(i-radius,i).every(v=>l<=Number(v))&&lows.slice(i+1,i+radius+1).every(v=>l<=Number(v));
  if(isHigh!==isLow)raw.push({i,v:isHigh?h:l,k:isHigh?'H':'L'});
 }
 const out=[];for(const p of raw){const prev=out[out.length-1];if(!prev){out.push(p);continue;}
  if(prev.k===p.k){if((p.k==='H'&&p.v>prev.v)||(p.k==='L'&&p.v<prev.v))out[out.length-1]=p;continue;}
  if(Math.abs(p.v-prev.v)>=minSwing)out.push(p);
 }return out;
}
function arrowSegment(a,b,x,y,color='#f3c66b',width=2.8){return '<line x1="'+x(a.i)+'" y1="'+y(a.v)+'" x2="'+x(b.i)+'" y2="'+y(b.v)+'" stroke="'+color+'" stroke-width="'+width+'" stroke-linecap="round" marker-end="url(#ykElliottArrow)"/>';}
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
 // Elliott-style swing structure: completed OHLC pivots, alternating direction, volatility-scaled minimum size.
 const tr=data.map((r,i)=>{const prev=i?Number(data[i-1].close):Number(r.close);return Math.max(highs[i]-lows[i],Math.abs(highs[i]-prev),Math.abs(lows[i]-prev));});
 const atr=tr.slice(-14).reduce((a,b)=>a+b,0)/Math.max(1,tr.slice(-14).length),minSwing=Math.max(atr*.8,Number(data[data.length-1].close)*0.0001*5);
 const pivots=swingPivots(highs,lows,minSwing,3);
 parts.unshift('<defs><marker id="ykElliottArrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0 0 L0 6 L9 3 z" fill="#f3c66b"/></marker></defs>');
 for(let i=0;i<pivots.length-1;i++)parts.push(arrowSegment(pivots[i],pivots[i+1],X,Y));
 pivots.forEach((p,i)=>{const x=X(p.i),y=Y(p.v),dy=p.k==='H'?-12:17;parts.push('<circle cx="'+x+'" cy="'+y+'" r="4" fill="#f3c66b" stroke="#091726" stroke-width="1.5"/><text x="'+x+'" y="'+(y+dy)+'" fill="#f3c66b" font-size="11" font-weight="700" text-anchor="middle">'+elliottLabel(i)+'</text>');});
 const ticks=[0,Math.floor((data.length-1)/2),data.length-1];ticks.forEach((i,j)=>{const d=new Date(Number(data[i].ts)),t=d.toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});parts.push('<text x="'+X(i)+'" y="208" fill="#9ab0c8" font-size="9" text-anchor="'+(j===0?'start':j===2?'end':'middle')+'">'+esc(t)+'</text>');});
 parts.push('<text x="'+(W-right)+'" y="225" fill="#b5c6d9" font-size="9" text-anchor="end">کندل‌های تاریخی بسته‌شده · برچسب‌های ۱ تا ۵ و A تا C ساختار موجی پیشنهادی</text>');
 svg.innerHTML=parts.join('');
 const last=data[data.length-1];label.textContent='نمودار کندلی OHLC واقعی با محور قیمت و زمان · '+data.length+' کندل · قیمت آخر '+fmt(last.close)+' · '+pivots.length+' پیوت تاریخی محلی'+(wave?' · جهت '+wave.direction+' · حرکت ۵ کندلی '+Number(wave.five_bar_log_move).toFixed(6)+' · حرکت ۲۰ کندلی '+Number(wave.twenty_bar_log_move).toFixed(6):'')+'؛ پیوت‌ها فقط از تاریخچه بسته‌شده استخراج شده‌اند.';
}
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
 const wh=valid.map(r=>Number.isFinite(Number(r.high))?Number(r.high):Number(r.close)),wl=valid.map(r=>Number.isFinite(Number(r.low))?Number(r.low):Number(r.close));
 const waveStart=Math.max(0,valid.length-14),waveAtr=valid.slice(waveStart).reduce((sum,r,j)=>{const idx=waveStart+j,prev=idx>0?Number(valid[idx-1].close):Number(r.close);return sum+Math.max(wh[idx]-wl[idx],Math.abs(wh[idx]-prev),Math.abs(wl[idx]-prev));},0)/Math.max(1,valid.length-waveStart);
 const wavePivots=swingPivots(wh,wl,Math.max(waveAtr*.8,Number(valid[valid.length-1].close)*0.0001*2),3);
 const px=i=>xTime(valid[i].ts),py=v=>yPrice(v);
 parts.push('<defs><marker id="ykWaveletArrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto"><path d="M0 0 L0 6 L9 3 z" fill="#f3c66b"/></marker></defs>');
 for(let i=0;i<wavePivots.length-1;i++){const a=wavePivots[i],b=wavePivots[i+1];parts.push('<line x1="'+px(a.i)+'" y1="'+py(a.v)+'" x2="'+px(b.i)+'" y2="'+py(b.v)+'" stroke="#f3c66b" stroke-width="2.5" marker-end="url(#ykWaveletArrow)"/>');}
 wavePivots.forEach((p,i)=>{const xx=px(p.i),yy=py(p.v);parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="3.5" fill="#f3c66b"/><text x="'+xx+'" y="'+(yy+(p.k==='H'?-9:13))+'" fill="#f3c66b" font-size="9" font-weight="700" text-anchor="middle">'+elliottLabel(i)+'</text>');});
 valid.forEach(r=>{const x=xTime(r.ts),c=Number(r.close);parts.push('<circle cx="'+x+'" cy="'+yPrice(c)+'" r="1.8" fill="#d9f7e9"/>');});
 const last=valid[valid.length-1],lastX=xTime(last.ts),lastY=yPrice(Number(last.close));
 parts.push('<circle cx="'+lastX+'" cy="'+lastY+'" r="4" fill="#f3c66b"/><text x="18" y="'+(pTop+18)+'" fill="#eaf4ff" font-size="12" font-weight="700">قیمت واقعی · Close</text><text x="'+(W-right-2)+'" y="'+(lastY-8)+'" fill="#f3c66b" font-size="10" text-anchor="end">'+fmt(last.close)+'</text>');
 // Time ticks are shared by the real-price panel and each Haar detail scale.
 const tickIndices=[0,Math.floor((valid.length-1)/2),valid.length-1];
 const timeLabel=ts=>new Date(Number(ts)).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
 tickIndices.forEach((i,j)=>{const x=xTime(valid[i].ts),anchor=j===0?'start':j===2?'end':'middle',t=esc(timeLabel(valid[i].ts));parts.push('<text x="'+x+'" y="'+(pTop+priceLane-10)+'" fill="#9ab0c8" font-size="9" text-anchor="'+anchor+'">'+t+'</text>');});
 const returns=[];for(let i=1;i<valid.length;i++){const a=Number(valid[i-1].close),b=Number(valid[i].close);if(a>0&&b>0)returns.push({value:Math.log(b/a),ts:Number(valid[i].ts)});}
 keys.forEach((scale,idx)=>{
  const block=2*scale,start=returns.length-(Math.floor(returns.length/block)*block),coeff=[];
  for(let offset=start;offset+block<=returns.length;offset+=block){
   const leftBlock=returns.slice(offset,offset+scale),rightBlock=returns.slice(offset+scale,offset+block);
   if(leftBlock.length!==scale||rightBlock.length!==scale)continue;
   const mean=a=>a.reduce((sum,p)=>sum+p.value,0)/a.length;
   coeff.push({value:(mean(leftBlock)-mean(rightBlock))/Math.sqrt(2),ts:rightBlock[rightBlock.length-1].ts});
  }
  const y0=top+priceLane+idx*detailLane,mid=y0+53;
  parts.push('<rect x="8" y="'+y0+'" width="884" height="104" rx="8" fill="'+(idx%2?'#0c1d30':'#0a192a')+'" stroke="#29415d"/>');
  parts.push('<text x="18" y="'+(y0+16)+'" fill="#eaf4ff" font-size="11" font-weight="700">Haar · مقیاس '+scale+' · '+block+' بازده</text>');
  if(coeff.length<2){parts.push('<text x="450" y="'+(mid+4)+'" fill="#e9bc48" text-anchor="middle">تاریخچه کافی نیست</text>');return;}
  const maxAbs=Math.max(...coeff.map(p=>Math.abs(p.value)),1e-12),x0=left,x1=W-right,Y=v=>mid-(v/maxAbs)*29;
  parts.push('<path d="M'+x0+' '+mid+'H'+x1+'" stroke="#7890aa" stroke-dasharray="3 4"/>');
  const pts=coeff.map(p=>xTime(p.ts)+','+Y(p.value)).join(' ');
  parts.push('<polyline points="'+pts+'" fill="none" stroke="#55c8ff" stroke-width="1.8" stroke-linejoin="round"/>');
  coeff.forEach(p=>{const x=xTime(p.ts),y=Y(p.value);parts.push('<circle cx="'+x+'" cy="'+y+'" r="2" fill="#8de8d0"/>');});
  parts.push('<text x="'+(W-right-2)+'" y="'+(y0+31)+'" fill="#8fa9c4" font-size="9" text-anchor="end">ضریب جزئیات (بازده لگاریتمی، بدون واحد قیمت)</text>');
 });
 svg.innerHTML=parts.join('');
 label.textContent='بالا: مسیر قیمت Close واقعی با محور عمودی قیمت و محور افقی زمان. پایین: ضرایب جزئیات Haar در مقیاس‌های 1، 2، 4 و 8، هم‌تراز با همان زمان. انرژی موتور: '+keys.map(k=>'S'+k+' '+(Number.isFinite(Number(energy['scale_'+k]))?Number(energy['scale_'+k]).toExponential(2):'—')).join(' · ')+'. ضرایب موجک بدون واحد قیمت‌اند و با نمودار قیمت اشتباه گرفته نمی‌شوند؛ خروجی پژوهشی و اعتبارسنجی‌نشده است.';
}
function renderFuture(path){
 const rows=(path||[]).filter(x=>Number.isFinite(Number(x.q50))&&Number.isFinite(Number(x.q05))&&Number.isFinite(Number(x.q95)));
 const svg=$('ykFutureChart'),label=$('ykFutureText'),W=900,H=320,left=84,right=24,top=24,bottom=258;
 svg.setAttribute('viewBox','0 0 '+W+' '+H);
 if(!rows.length){svg.innerHTML='';label.innerHTML='<div class="yk-row">مسیر آینده در دسترس نیست.</div>';return;}
 const lo=Math.min(...rows.map(x=>Number(x.q05))),hi=Math.max(...rows.map(x=>Number(x.q95))),pad=(hi-lo||Math.max(Math.abs(hi)*.0001,1e-8))*.08,min=lo-pad,max=hi+pad,span=max-min;
 const X=i=>left+i*(W-left-right)/Math.max(1,rows.length-1),Y=v=>bottom-(Number(v)-min)/span*(bottom-top);
 const parts=['<defs><marker id="ykFutureArrow" markerWidth="12" markerHeight="12" refX="10" refY="4" orient="auto"><path d="M0 0 L0 8 L11 4 z" fill="#49d6a0"/></marker><marker id="ykFutureWaveArrow" markerWidth="12" markerHeight="12" refX="10" refY="4" orient="auto"><path d="M0 0 L0 8 L11 4 z" fill="#f3c66b"/></marker></defs><rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 for(let g=0;g<=4;g++){const v=max-(max-min)*g/4,y=top+(bottom-top)*g/4;parts.push('<path d="M'+left+' '+y+'H'+(W-right)+'" stroke="#29415d" stroke-dasharray="3 5"/><text x="'+(left-10)+'" y="'+(y+3)+'" fill="#a9bdd3" font-size="10" text-anchor="end">'+fmt(v)+'</text>');}
 const upper=rows.map((r,i)=>X(i)+','+Y(r.q95)).join(' '),lower=rows.slice().reverse().map((r,j)=>X(rows.length-1-j)+','+Y(r.q05)).join(' ');
 parts.push('<polygon points="'+upper+' '+lower+'" fill="#5ca9ff" opacity=".16"/>');
 const med=rows.map((r,i)=>X(i)+','+Y(r.q50)).join(' ');
 parts.push('<polyline points="'+med+'" fill="none" stroke="#49d6a0" stroke-width="2.2" stroke-dasharray="5 3"/>');
 for(let i=0;i<rows.length-1;i++)parts.push('<line x1="'+X(i)+'" y1="'+Y(rows[i].q50)+'" x2="'+X(i+1)+'" y2="'+Y(rows[i+1].q50)+'" stroke="#49d6a0" stroke-width="2.8" marker-end="url(#ykFutureArrow)"/>');
 const vals=rows.map(r=>Number(r.q50)),spread=rows.map(r=>Math.abs(Number(r.q95)-Number(r.q05))).sort((a,b)=>a-b),minSwing=(spread[Math.floor(spread.length/2)]||0)*.35;
 const piv=swingPivots(vals,vals,minSwing,1);
 for(let i=0;i<piv.length-1;i++)parts.push('<line x1="'+X(piv[i].i)+'" y1="'+Y(piv[i].v)+'" x2="'+X(piv[i+1].i)+'" y2="'+Y(piv[i+1].v)+'" stroke="#f3c66b" stroke-width="3.5" marker-end="url(#ykFutureWaveArrow)"/>');
 piv.forEach((p,i)=>{const xx=X(p.i),yy=Y(p.v);parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="4.5" fill="#f3c66b"/><text x="'+xx+'" y="'+(yy+(p.k==="H"?-12:18))+'" fill="#f3c66b" font-size="12" font-weight="700" text-anchor="middle">'+elliottLabel(i)+'</text>');});
 const timeOf=r=>Number(r.event_time_ms??r.ts??r.timestamp);
 const labels=[0,Math.floor((rows.length-1)/2),rows.length-1];labels.forEach((i,j)=>{const t=timeOf(rows[i]),txt=Number.isFinite(t)?esc(new Date(t).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})):'گام '+(i+1);parts.push('<text x="'+X(i)+'" y="282" fill="#a9bdd3" font-size="10" text-anchor="'+(j===0?'start':j===2?'end':'middle')+'">'+txt+'</text>');});
 parts.push('<text x="12" y="16" fill="#dbe8f6" font-size="10">قیمت</text><text x="'+(W-right)+'" y="307" fill="#8fa9c4" font-size="10" text-anchor="end">مسیر پیش‌بینی q50 · پیکان جهت حرکت · شمارش موج پیشنهادی</text>');
 svg.innerHTML=parts.join('');
 label.innerHTML='<div class="yk-row">قیمت میانه افق: '+fmt(rows[rows.length-1].q50)+' · بازه q05–q95: '+fmt(rows[rows.length-1].q05)+' تا '+fmt(rows[rows.length-1].q95)+'</div><div class="yk-row">مسیر میانه با پیکان جهت‌دار و نقاط چرخش پیشنهادی الیوت نمایش داده شده است؛ این شمارش تا آزمون تاریخی مستقل، تأییدشده نیست.</div>';
}
function renderMultiLayer(map){
const frames=['D1','H4','M15','M5'];
if(!map||!Array.isArray(map.layers)){ $('ykPathStatus').textContent='نقشه چندلایه در دسترس نیست.'; return; }
const layerByFrame=Object.fromEntries(map.layers.map(x=>[x.frame,x]));
frames.forEach(frame=>{
 const layer=layerByFrame[frame]||{}, rows=Array.isArray(layer.points)?layer.points:[];
 const chart=$('ykPath'+frame), textBox=$('ykPath'+frame+'Text');
 if(!chart||!textBox)return;
 if(!rows.length){chart.innerHTML='<text x="350" y="115" fill="#a8bbd2" text-anchor="middle">داده معتبر '+frame+' موجود نیست</text>';textBox.innerHTML='<div class="yk-row">WAIT · کندل بسته‌شده کافی نیست؛ مسیر پیش‌بینی ساخته نشد.</div>';return;}
 const originPrice=Number(layer.last_observed_close),originTime=Number(layer.last_observed_bar_ts_ms);
 const points=rows.filter(r=>Number.isFinite(Number(r.q50))&&Number.isFinite(Number(r.event_time_ms)));
 if(!points.length){chart.innerHTML='<text x="350" y="115" fill="#e9bc48" text-anchor="middle">نقاط پیش‌بینی معتبر نیستند</text>';textBox.textContent='WAIT · داده قیمت یا زمان معتبر برای مسیر آینده وجود ندارد.';return;}
 const allPrices=points.flatMap(r=>[Number(r.q05),Number(r.q50),Number(r.q95)]).filter(Number.isFinite);
 if(Number.isFinite(originPrice)&&originPrice>0)allPrices.push(originPrice);
 const lo=Math.min(...allPrices),hi=Math.max(...allPrices),pad=(hi-lo||Math.max(Math.abs(hi)*0.00015,0.00001))*0.10,min=lo-pad,max=hi+pad,span=max-min;
 const times=points.map(r=>Number(r.event_time_ms));
 const tMin=Number.isFinite(originTime)?Math.min(originTime,...times):Math.min(...times);
 const tMax=Math.max(...times),tSpan=tMax-tMin;
 const W=700,H=250,left=86,right=18,top=28,bottom=194;
 const xTime=t=>left+(tSpan>0?(Number(t)-tMin)/tSpan:0.5)*(W-left-right);
 const yPrice=p=>bottom-((Number(p)-min)/span)*(bottom-top);
 const turns=(Array.isArray(layer.turning_candidates)?layer.turning_candidates:[]).filter(t=>Number.isFinite(Number(t.event_time_ms))&&Number.isFinite(Number(t.price_q50))).slice().sort((a,b)=>Number(a.event_time_ms)-Number(b.event_time_ms));
 const significant=layer.wave_status!=='BELOW_MINIMUM_WAVE_THRESHOLD';
 const xy=[...(Number.isFinite(originPrice)&&originPrice>0&&Number.isFinite(originTime)?[{t:originTime,p:originPrice,origin:true}]:[]),...turns.map(t=>({t:Number(t.event_time_ms),p:Number(t.price_q50),turn:t})),{t:Number(points[points.length-1].event_time_ms),p:Number(points[points.length-1].q50),row:points[points.length-1],endpoint:true}];
 const upper=points.map(r=>xTime(r.event_time_ms)+','+yPrice(Number(r.q95))).join(' ');
 const lower=points.slice().reverse().map(r=>xTime(r.event_time_ms)+','+yPrice(Number(r.q05))).join(' ');
 const parts=['<defs><marker id="ykArrow'+frame+'" markerWidth="14" markerHeight="14" refX="12" refY="5" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 L0 10 L13 5 z" fill="#49d6a0"/></marker></defs><rect x="0" y="0" width="'+W+'" height="'+H+'" rx="10" fill="#091726"/>'];
 for(let g=0;g<=4;g++){const value=max-(max-min)*g/4,y=top+(bottom-top)*g/4;parts.push('<path d="M'+left+' '+y+'H'+(W-right)+'" stroke="#29415d" stroke-dasharray="3 5"/><text x="'+(left-9)+'" y="'+(y+3)+'" fill="#a9bdd3" font-size="10" text-anchor="end">'+fmt(value)+'</text>');}
 parts.push('<text x="10" y="15" fill="#dbe8f6" font-size="10">قیمت</text>');
 if(points.length>1)parts.push('<polygon points="'+upper+' '+lower+'" fill="#5ca9ff" opacity=".13"/>');
 const rawMedian=points.map(r=>xTime(r.event_time_ms)+','+yPrice(Number(r.q50))).join(' ');
 if(rawMedian)parts.push('<polyline points="'+rawMedian+'" fill="none" stroke="#7d94ad" stroke-width="1.5" stroke-dasharray="4 4" opacity=".75"/>');
 if(significant){for(let i=0;i<xy.length-1;i++){const a=xy[i],b=xy[i+1];parts.push('<line x1="'+xTime(a.t)+'" y1="'+yPrice(a.p)+'" x2="'+xTime(b.t)+'" y2="'+yPrice(b.p)+'" stroke="#49d6a0" stroke-width="3.8" stroke-linecap="round" marker-end="url(#ykArrow'+frame+')"/>');}}
 xy.forEach((p,i)=>{const xx=xTime(p.t),yy=yPrice(p.p);if(p.origin){parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="5" fill="#f3c66b" stroke="#091726" stroke-width="2"/><text x="'+(xx+7)+'" y="'+(yy-10)+'" fill="#f3c66b" font-size="10">مبدأ</text>');}else if(p.turn){const isHigh=String(p.turn.candidate_type).includes('HIGH');parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="5" fill="#f3c66b" stroke="#091726" stroke-width="2"/><text x="'+xx+'" y="'+(yy+(isHigh?-12:18))+'" fill="#f3c66b" font-size="11" font-weight="700" text-anchor="middle">'+elliottLabel(Math.max(0,turns.indexOf(p.turn)))+'</text>');}else{parts.push('<circle cx="'+xx+'" cy="'+yy+'" r="5" fill="#49d6a0" stroke="#091726" stroke-width="2"/><text x="'+(xx-7)+'" y="'+(yy-11)+'" fill="#8de8d0" font-size="10" text-anchor="end">مقصد</text>');}});

 const timeLabel=ms=>{try{return new Date(Number(ms)).toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});}catch(_){return '—';}};
 const tickTimes=[tMin,(tMin+tMax)/2,tMax];tickTimes.forEach((t,j)=>{const anchor=j===0?'start':j===2?'end':'middle';parts.push('<text x="'+xTime(t)+'" y="216" fill="#a9bdd3" font-size="9" text-anchor="'+anchor+'">'+esc(timeLabel(t))+'</text>');});
 const last=points[points.length-1];
 const thresholdText='حداقل دامنه موج: '+fmt(layer.min_swing_price)+' ('+Number(layer.min_swing_pips||0).toFixed(1)+' پیپ؛ '+Number(layer.min_swing_atr||0).toFixed(2)+' ATR)';
 parts.push('<text x="'+left+'" y="239" fill="#8fa9c4" font-size="9">'+(significant?'پیکان‌ها فقط موج‌های عبورکرده از آستانه نوسان را نشان می‌دهند':'حرکت پیش‌بینی‌شده به آستانه موج مستقل نرسیده است')+'</text>');
 chart.setAttribute('viewBox','0 0 '+W+' '+H);
 chart.innerHTML=parts.join('');
 const fmtTime=t=>{try{return new Date(Number(t)).toLocaleString('fa-IR',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});}catch(_){return '—';}};
 const pointsHtml=xy.filter(p=>p.turn||p.endpoint).map((p,i)=>'<div class="yk-row">نقطه موج '+(i+1)+' · قیمت '+fmt(p.p)+' · زمان '+esc(fmtTime(p.t))+(p.turn?' · دامنه موج '+Number(p.turn.swing_size_pips||0).toFixed(1)+' پیپ ('+Number(p.turn.swing_size_atr||0).toFixed(2)+' ATR)':' · مقصد مسیر')+'</div>').join('');
 const turnHtml=turns.length?'<div class="yk-row">قله/دره‌های نمایش‌داده‌شده فقط پس از عبور دامنه از آستانه '+Number(layer.min_swing_atr||0).toFixed(2)+' ATR ثبت می‌شوند؛ هیچ موج سه‌پیپی به‌عنوان موج مستقل رسم نمی‌شود.</div>':'<div class="yk-row">موج برگشتی معناداری بالاتر از آستانه نوسان این تایم‌فریم شناسایی نشد.</div>';
 const waveStatus='<div class="yk-row">'+(significant?'حرکت از حداقل دامنه موج عبور کرده است.':'حرکت زیر آستانه موج مستقل است؛ پیکان موجی رسم نشده است.')+' · '+thresholdText+'</div>';
 textBox.innerHTML='<div class="yk-row"><b>'+esc(layer.label||frame)+'</b> · مبدأ '+fmt(originPrice)+' ('+esc(fmtTime(originTime))+') · مقصد '+fmt(last.q50)+' ('+esc(fmtTime(last.event_time_ms))+')</div>'+waveStatus+turnHtml+pointsHtml;
});
$('ykPathStatus').textContent='نقشه موجی YK65: مسیرهای قیمت میانه با پیکان جهت‌دار، مبدأ/مقصد، زمان و قیمت هر گام. برچسب‌های ۱ تا ۵ و A تا C شمارش پیشنهادی روی خم‌های مسیر پیش‌بینی‌اند، نه تأیید قطعی الیوت. خروجی پژوهشی و کالیبره‌نشده است.';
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
async function load(){const symbol=$('ykSymbol').value,horizon=$('ykHorizon').value;$('ykStatus').textContent='در حال اجرای هشت موتور YK65…';try{const r=await fetch('/api/yk65/research-engines?symbol='+symbol+'&horizon='+horizon,{cache:'no-store'});const d=await r.json();if(!r.ok)throw new Error(d.detail||('HTTP '+r.status));const items=(d.outputs||[]).filter(x=>x.symbol===symbol&&x.horizon===horizon);const get=id=>items.find(x=>x.engine_id===id)||{};const e2=get('E2'),e3=get('E3'),e4=get('E4'),e6=get('E6'),sig=e6.numeric_signal||{};$('ykStatus').textContent='وضعیت داده: '+d.state+' · '+symbol+' · '+horizon+' · '+items.length+' خروجی موتور';$('ykSignal').innerHTML=[['جهت',sig.side||'WAIT'],['قیمت مبنا',fmt(sig.entry_reference)],['قیمت هدف',fmt(sig.target_price)],['حد حفاظتی پژوهشی',fmt(sig.protective_boundary)],['تغییر مورد انتظار',sig.expected_change_percent==null?'—':Number(sig.expected_change_percent).toFixed(4)+'%'],['افق',String(sig.forecast_horizon_bars||'—')+' کندل · '+(sig.forecast_horizon_timeframe||'—')]].map(x=>'<div class="yk-metric"><small>'+x[0]+'</small><strong>'+esc(x[1])+'</strong></div>').join('');renderWave(e2.chart_series,e2.wave_state);renderWavelet(e3.wavelet,e3.chart_series);renderFuture((e6.probabilistic_price_path||{}).path_quantiles);renderMultiLayer(e6.multilayer_future_path);const z=e4.turning_point_candidates||{};$('ykTurning').innerHTML='<div class="yk-row">ناحیه مرجع سقف: '+fmt(z.top_price_zone?.lower)+' تا '+fmt(z.top_price_zone?.upper)+' · '+esc(z.price_zone_status||'')+'</div><div class="yk-row">ناحیه مرجع کف: '+fmt(z.bottom_price_zone?.lower)+' تا '+fmt(z.bottom_price_zone?.upper)+' · زمان چرخش: '+esc(z.time_estimation_status||'برآورد نشده')+'</div>';$('ykEngines').innerHTML=items.map(x=>'<div class="yk-row"><b>'+esc(x.engine_id)+' · '+esc(x.engine_name)+'</b><br>'+esc(x.state)+' · '+esc(x.scientific_status)+' · '+esc(x.reason||'محاسبه شد')+'</div>').join('');}catch(e){$('ykStatus').textContent='خطا در دریافت خروجی: '+e.message;$('ykSignal').innerHTML='<div class="yk-metric">WAIT · داده معتبر در دسترس نیست</div>';}}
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