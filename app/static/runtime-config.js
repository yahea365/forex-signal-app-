/* Public runtime settings only. Never place Do not put credentials in this public file. */
(function (root) {
  'use strict';
  root.FX_RUNTIME_CONFIG = Object.freeze({
    // Empty keeps the hosted PWA on its own origin. Native builds must set an HTTPS API origin.
    apiBaseUrl: ''
  });
})(typeof window !== 'undefined' ? window : globalThis);


/* Candle chart runtime: both live FX panels share the validated API and selected timeframe. */
(function (root) {
  'use strict';
  const byId = id => root.document && root.document.getElementById(id);
  const palette = { up: '#38c98b', down: '#ff6b76', grid: '#26364d', text: '#9fb0c6' };
  function drawCandles(rows, targetId='candleChart') {
    const svg=byId(targetId); if(!svg)return;
    if(!Array.isArray(rows)||rows.length<2){svg.innerHTML='<text x="450" y="170" fill="#9fb0c6" text-anchor="middle" font-size="16">کندل معتبر کافی نیست</text>';return;}
    const valid=rows.every(c=>{const o=Number(c.open),h=Number(c.high),l=Number(c.low),cl=Number(c.close),ts=Number(c.ts);return [o,h,l,cl,ts].every(Number.isFinite)&&h>=Math.max(o,cl,l)&&l<=Math.min(o,cl,h);});
    if(!valid){svg.innerHTML='<text x="450" y="170" fill="#ff6b76" text-anchor="middle" font-size="15">ساختار کندل دریافتی معتبر نیست</text>';return;}
    const W=900,H=340,L=18,R=82,T=18,B=34,pw=W-L-R,ph=H-T-B,vals=rows.flatMap(c=>[Number(c.high),Number(c.low)]);
    let min=Math.min(...vals),max=Math.max(...vals);if(max<=min)max=min+0.0001;const pad=(max-min)*.08;min-=pad;max+=pad;
    const y=v=>T+(max-v)/(max-min)*ph,step=pw/rows.length,bw=Math.max(2,Math.min(9,step*.62));let out='';
    for(let k=0;k<=4;k++){const v=max-(max-min)*k/4,yy=T+ph*k/4;out+='<line x1="'+L+'" y1="'+yy+'" x2="'+(W-R)+'" y2="'+yy+'" stroke="'+palette.grid+'"/><text x="'+(W-8)+'" y="'+(yy+4)+'" fill="'+palette.text+'" font-size="11" text-anchor="end">'+v.toFixed(5)+'</text>';}
    rows.forEach((c,i)=>{const x=L+step*(i+.5),o=Number(c.open),cl=Number(c.close),hi=Number(c.high),lo=Number(c.low),color=cl>=o?palette.up:palette.down,top=y(Math.max(o,cl)),bot=y(Math.min(o,cl)),title=new Date(Number(c.ts)).toLocaleString('fa-IR')+' | O '+o+' H '+hi+' L '+lo+' C '+cl;out+='<line x1="'+x+'" y1="'+y(hi)+'" x2="'+x+'" y2="'+y(lo)+'" stroke="'+color+'" stroke-width="1.5"/><rect x="'+(x-bw/2)+'" y="'+top+'" width="'+bw+'" height="'+Math.max(1,bot-top)+'" fill="'+color+'" rx="1"><title>'+title+'</title></rect>';});
    for(let k=0;k<5;k++){const idx=Math.min(rows.length-1,Math.floor(k*(rows.length-1)/4)),x=L+step*(idx+.5);out+='<text x="'+x+'" y="'+(H-10)+'" fill="'+palette.text+'" font-size="10" text-anchor="middle">'+new Date(Number(rows[idx].ts)).toLocaleDateString('fa-IR',{month:'2-digit',day:'2-digit'})+'</text>';}
    svg.innerHTML=out;
  }
  async function loadChart(symbol='EURUSD',targetId='candleChart',metaId='chartMeta'){
    const tf=byId('chartTimeframe')?.value||'M15',meta=byId(metaId);if(!meta||typeof root.api!=='function')return;
    meta.textContent='در حال دریافت کندل‌های تأییدشده…';
    try{const r=await root.api('/api/candles?symbol='+encodeURIComponent(symbol)+'&timeframe='+encodeURIComponent(tf)+'&limit=100');
      if(!r.valid||!Array.isArray(r.candles)||r.candles.length<2){drawCandles([],targetId);meta.textContent=r.message||'داده معتبر برای نمودار موجود نیست.';return;}
      drawCandles(r.candles,targetId);const last=r.last_candle_at?new Date(r.last_candle_at).toLocaleString('fa-IR'):'—';
      meta.textContent=(symbol==='EURUSD'?'EUR/USD':'GBP/USD')+' · '+tf+' · '+r.count+' کندل بسته · منبع قیمت: '+(r.source||'تأییدنشده')+' · آخرین کندل: '+last;
    }catch(e){drawCandles([],targetId);meta.textContent=e?.message||'دریافت نمودار ناموفق بود.';}
  }
  async function loadBothCharts(){await Promise.all([loadChart(byId('chartSymbol')?.value||'EURUSD','candleChart','chartMeta'),loadChart('GBPUSD','gbpCandleChart','gbpChartMeta')]);}
  root.drawCandles=drawCandles;root.loadChart=loadChart;root.loadBothCharts=loadBothCharts;
  if(root.document){byId('refreshChart')?.addEventListener('click',loadBothCharts);byId('chartSymbol')?.addEventListener('change',loadBothCharts);byId('chartTimeframe')?.addEventListener('change',loadBothCharts);}
})(typeof window!=='undefined'?window:globalThis);
