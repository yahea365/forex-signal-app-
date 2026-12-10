(function(){
'use strict';
const $=id=>document.getElementById(id);
let snapshot=null,lastAnalysis=null,lastForecast=null;
const cfg=window.FX_RUNTIME_CONFIG||{};
const api=async(path,body)=>{
 if(cfg.offlineMode||cfg.backendStatus==='not_configured')throw new Error('این نسخه پیش‌نمایش آفلاین است؛ تحلیل زنده به سرور ELIA QUANT نیاز دارد.');
 const url=(cfg.apiBaseUrl||location.origin)+path;
 const headers=body?{'Content-Type':'application/json'}:{};
 if(path.includes('/api/quant/ledger/')){
  const key=localStorage.getItem('elia_quant_ledger_key')||'';
  if(key)headers['X-Elia-Ledger-Key']=key;
 }
 const r=await fetch(url,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined,cache:'no-store'});
 const data=await r.json().catch(()=>({detail:'پاسخ سرور قابل خواندن نیست.'}));
 if(!r.ok)throw new Error(data.detail||('HTTP '+r.status));
 return data;
};
function show(id,value){$(id).textContent=typeof value==='string'?value:JSON.stringify(value,null,2);}
function escapeHtml(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function status(text,good){$('connection').textContent=text;$('connection').className='pill '+(good?'good':'bad');}
function activeTab(name){
 const panels=Array.from(document.querySelectorAll('[data-panel]'));
 if(!panels.some(panel=>panel.dataset.panel===name))return false;
 document.querySelectorAll('[data-tab]').forEach(button=>{
  const selected=button.dataset.tab===name;
  button.classList.toggle('active',selected);
  button.setAttribute('aria-selected',selected?'true':'false');
  button.tabIndex=selected?0:-1;
 });
 panels.forEach(panel=>{
  const selected=panel.dataset.panel===name;
  panel.hidden=!selected;
  panel.setAttribute('aria-hidden',selected?'false':'true');
 });
 document.body.dataset.activeTab=name;
 return true;
}
window.eliaQuantNavigate=activeTab;
// Use delegated capture handlers as well as native button handlers. This avoids
// WebView tap/click quirks when the sticky navigation is repainted or scrolled.
function handleQuantTabActivation(event){
 const target=event.target instanceof Element?event.target:event.target?.parentElement;
 const button=target?.closest('.tabs [data-tab]');
 if(!button)return;
 if(event.type==='pointerup' && event.pointerType==='mouse')return;
 event.preventDefault();
 activeTab(button.dataset.tab);
}
document.addEventListener('click',handleQuantTabActivation,true);
document.addEventListener('pointerup',handleQuantTabActivation,true);
document.querySelectorAll('.tabs [data-tab]').forEach(button=>{
 button.type='button';
 button.setAttribute('role','tab');
 button.setAttribute('aria-selected',button.classList.contains('active')?'true':'false');
 button.onclick=()=>activeTab(button.dataset.tab);
});
document.documentElement.dataset.quantNavigation='ready';
(()=>{const picker=$('eliaThemeSelect');if(!picker)return;const allowed=['dark-pro','midnight-blue','light-premium'];let saved='dark-pro';try{saved=localStorage.getItem('elia_trade_theme')||saved}catch(_){}const apply=value=>{const theme=allowed.includes(value)?value:'dark-pro';document.body.dataset.theme=theme;picker.value=theme;const meta=document.querySelector('meta[name="theme-color"]');if(meta)meta.content=theme==='light-premium'?'#f1f5fa':theme==='midnight-blue'?'#071426':'#090909';try{localStorage.setItem('elia_trade_theme',theme)}catch(_){}};apply(saved);picker.addEventListener('change',()=>apply(picker.value));})();
function sampleTemplate(){return {bars:{EURUSD:{M5:[],M15:[],H1:[],H4:[],D1:[]},GBPUSD:{M5:[],M15:[],H1:[],H4:[],D1:[]}},quotes:{EURUSD:{bid:0,ask:0,ts:0,source:'provider'},GBPUSD:{bid:0,ask:0,ts:0,source:'provider'}},dxy:{status:'unknown',trend:'UNKNOWN'},news:{status:'unknown',events:[]},rate_differentials:{}};}
function parseSnapshot(){const raw=$('snapshotInput').value.trim();if(!raw)throw new Error('ابتدا فایل JSON را انتخاب یا داده را در کادر وارد کن.');const data=JSON.parse(raw);if(!data||typeof data!=='object'||!data.bars)throw new Error('ساختار snapshot معتبر نیست؛ بخش bars وجود ندارد.');snapshot=data;renderMarketPages(data);$('snapshotStatus').textContent='Snapshot خوانده شد؛ نمادها: '+Object.keys(data.bars).join('، ');return data;}
$('loadFile').onclick=async()=>{try{const f=$('snapshotFile').files[0];if(!f)throw new Error('فایل JSON را انتخاب کن.');autoDataMode=false;$('snapshotInput').value=await f.text();parseSnapshot();$('marketDataStatus').textContent='حالت ورود دستی فعال است؛ برای بازگشت به دریافت خودکار، دکمه به‌روزرسانی را بزن.';}catch(e){show('snapshotStatus',e.message);}};
$('snapshotFile').onchange=()=>{const f=$('snapshotFile').files[0];if(f)$('snapshotStatus').textContent='انتخاب شد: '+f.name+' · برای بارگذاری دکمه خواندن فایل را بزن.';};
let autoDataMode=true,marketFetchInFlight=false,autoSignalFetchInFlight=false,historyFetchInFlight=false;
let historyPrimed=false;
async function loadScanHistory(){try{const result=await api('/api/quant/scans/history?limit=100');const rows=result.items||[];$('scanHistoryOutput').innerHTML=rows.map(x=>'<div class="history-item"><div class="history-head"><b>'+escapeHtml(x.status)+'</b><span>'+escapeHtml(x.signal_count)+' سیگنال</span></div><div class="history-meta">'+escapeHtml(new Date(x.created_ms).toLocaleString('fa-IR'))+' · '+escapeHtml(x.summary?.symbols?.EURUSD?.status||'')+' / '+escapeHtml(x.summary?.symbols?.GBPUSD?.status||'')+'</div></div>').join('')||'هنوز چرخه‌ای در سرور ثبت نشده است.';}catch(e){$('scanHistoryOutput').textContent='تاریخچه اسکن سرور در دسترس نیست: '+e.message;}}
async function loadSignalHistory(){
 if(historyFetchInFlight||document.hidden)return;
 historyFetchInFlight=true;
 try{
  const result=await api('/api/quant/signals/history?limit=100');
  const items=result.items||[];
  $('signalHistorySummary').textContent='کل ثبت‌شده: '+result.total+' · باز: '+result.open;
  if(!items.length){$('signalHistoryList').innerHTML='<div class="empty">هنوز سیگنال خودکاری ثبت نشده است؛ پس از دریافت داده معتبر، سامانه به‌طور خودکار بررسی می‌کند.</div>';return;}
  const labels={OPEN:'باز',TP1:'هدف اول',TP2:'هدف دوم',TP3:'هدف سوم',TP1_DONE:'هدف اول کامل شد',TP2_DONE:'هدف دوم کامل شد',TP3_DONE:'هدف سوم کامل شد',TP_DONE:'همه اهداف',SL:'حد ضرر',EXPIRED:'منقضی'};
  $('signalHistoryList').innerHTML=items.map(x=>{
   const time=new Date(x.created_ms).toLocaleString('fa-IR');
   const targets=(x.take_profits||[]).map((v,i)=>'TP'+(i+1)+': '+Number(v).toFixed(5)).join(' · ');
   return '<article class="signal-card"><div class="signal-head"><strong>'+escapeHtml(x.symbol)+' · '+escapeHtml(x.direction)+' · '+escapeHtml(x.cycle)+'</strong><b class="'+(x.status==='SL'?'badText':x.status==='OPEN'?'wait':'goodText')+'">'+escapeHtml(labels[x.status]||x.status)+'</b></div><div class="signal-grid"><span>ورود: '+Number(x.entry).toFixed(5)+'</span><span>حد ضرر: '+(x.stop_loss==null?'—':Number(x.stop_loss).toFixed(5))+'</span><span>'+escapeHtml(targets||'هدف ثبت نشده')+'</span><span>موتور: '+escapeHtml(x.engine)+'</span></div><div class="small">'+escapeHtml(time)+(x.reason?' · '+escapeHtml(x.reason):'')+'</div></article>';
  }).join('');
  const newest=items[0];
  const previous=localStorage.getItem('elia_quant_last_signal_notice');
  if(!historyPrimed){localStorage.setItem('elia_quant_last_signal_notice',newest.id);historyPrimed=true;}
  else if(previous&&newest.id!==previous){
   const b=window.FXAndroidBridge;
   const fresh=items.filter(x=>x.id!==previous).slice(0,3);
   if(b&&fresh.length){try{if(!b.hasNotificationPermission())b.requestNotificationPermission();fresh.forEach(x=>b.showNotification('ELIA QUANT · '+x.symbol,x.direction+' · '+x.cycle+' · ورود '+Number(x.entry).toFixed(5)));}catch(_){}}
   localStorage.setItem('elia_quant_last_signal_notice',newest.id);
  }
 }catch(e){$('signalHistoryList').textContent='تاریخچه در دسترس نیست: '+e.message;}
 finally{historyFetchInFlight=false;}
}
$('refreshSignalHistory').onclick=loadSignalHistory;

async function loadLatestAutomaticSignals(){
 if(autoSignalFetchInFlight||document.hidden)return;
 autoSignalFetchInFlight=true;
 try{
  const result=await api('/api/quant/signals/latest');
  if(!result.analysis)return;
  const analysis=result.analysis;
  lastAnalysis=analysis;
  renderAnalysis(analysis);
  $('eightCoreOutput').innerHTML=renderEight(analysis);
  renderSignalPage(analysis);
  if(result.forecast){lastForecast=result.forecast;$('forecastOutput').innerHTML=renderForecast(result.forecast);}
  const composite=Object.entries(analysis.symbols||{}).map(([sym,item])=>'<div class="core"><strong>'+escapeHtml(sym)+' · موتور پیش‌بینی ترکیبی</strong>'+renderCompositeBrain(item.predictive_brain)+'</div>').join('');
  $('forecastPageOutput').innerHTML=renderForecast(result.forecast||{symbols:{}})+composite;
  $('modelOutput').innerHTML=renderCompositeBrain(((analysis.symbols||{})[$('modelSymbol').value]||{}).predictive_brain);
  const when=result.updated_at_ms?new Date(result.updated_at_ms).toLocaleTimeString('fa-IR'):'نامشخص';
  loadScanHistory();
  $('snapshotStatus').textContent='تحلیل هشت‌هسته‌ای خودکار روی سرور انجام شد · '+when+' · بدون اجرای معامله';
 }catch(e){ /* First run may still be in progress; the next poll retries. */ }
 finally{autoSignalFetchInFlight=false;}
}
async function loadLatestMarketData(){
 if(!autoDataMode||marketFetchInFlight||document.hidden)return;
 marketFetchInFlight=true;
 try{
  const result=await api('/api/quant/market-data/latest');
  if(!result.snapshot||!result.snapshot.bars)throw new Error('ساختار داده دریافتی معتبر نیست.');
  snapshot=result.snapshot;
  $('snapshotInput').value=JSON.stringify(snapshot,null,2);
  const report=result.report||{},parts=[];
  for(const sym of ['EURUSD','GBPUSD']){
   const frames=(report.candles||{})[sym]||{};
   parts.push(sym+': '+['M5','M15','H1','H4','D1'].map(tf=>tf+' '+((frames[tf]||{}).count||0)).join(' · '));
  }
  const q=report.fresh_quotes||0;
  const updated=result.updated_at_ms?new Date(result.updated_at_ms).toLocaleTimeString('fa-IR'):'نامشخص';
  const age=Math.max(0,Math.round((result.cache_age_ms||0)/1000));
  $('marketDataStatus').textContent=(result.state==='READY'?'داده خودکار فعال · کامل':'دریافت خودکار فعال · داده ناقص')+
   ' · آخرین به‌روزرسانی: '+updated+' · سن داده: '+age+' ثانیه · نوبت بعدی حداکثر '+(result.poll_interval_seconds||60)+' ثانیه'+
   ' · کندل آماده: '+(report.ready_timeframes||0)+'/10 · قیمت تازه: '+q+'/2 · '+parts.join(' | ');
  $('snapshotStatus').textContent='داده خودکار دریافت شد؛ تحلیل هشت‌هسته‌ای در سمت سرور به‌طور خودکار اجرا می‌شود.';
  loadLatestAutomaticSignals();
 }catch(e){
  $('marketDataStatus').textContent='دریافت خودکار در انتظار داده سرور است؛ تلاش مجدد انجام می‌شود. '+e.message;
 }finally{marketFetchInFlight=false;}
}
$('loadMarketData').textContent='فعال‌سازی / به‌روزرسانی فوری داده خودکار';
$('loadMarketData').onclick=()=>{autoDataMode=true;loadLatestMarketData();};
setInterval(loadLatestMarketData,20000);
setInterval(loadLatestAutomaticSignals,20000);
setInterval(loadSignalHistory,20000);
setInterval(loadScanHistory,60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){loadLatestMarketData();loadLatestAutomaticSignals();loadSignalHistory();loadScanHistory();}});


$('runEight').onclick=async()=>{try{const data=snapshot||parseSnapshot();$('eightCoreOutput').textContent='تحلیل هشت‌هسته‌ای در حال اجرا…';const result=await api('/api/quant/eight-core',{snapshot:data});lastAnalysis=result;renderAnalysis(result);$('eightCoreOutput').innerHTML=renderEight(result);}catch(e){show('eightCoreOutput','خطا: '+e.message);}};
$('runForecast').onclick=async()=>{try{const data=snapshot||parseSnapshot();$('forecastOutput').textContent='محاسبه توزیع احتمالاتی…';const result=await api('/api/quant/forecast',{snapshot:data});lastForecast=result;$('forecastOutput').innerHTML=renderForecast(result);}catch(e){show('forecastOutput','خطا: '+e.message);}};
function renderAnalysis(r){for(const [sym,prefix] of [['EURUSD','eur'],['GBPUSD','gbp']]){const item=((r.symbols||{})[sym]||{});const signals=item.signals||[];$(prefix+'State').textContent=signals.length?signals.map(s=>s.direction+' · '+(s.cycle||s.engine||'SETUP')).join(' | '):'WAIT · سیگنال تأییدشده‌ای وجود ندارد';$(prefix+'Detail').textContent=(item.blocked_reasons||[]).join(' | ')||'وضعیت: '+(item.market_status||item.status||'نامشخص')+' · تعداد سیگنال: '+signals.length;}renderSignalPage(r);}
function renderSignalPage(r){const out=[];for(const [sym,item] of Object.entries(r.symbols||{})){const signals=item.signals||[];if(!signals.length){out.push('<article class="signal-card"><div class="signal-head"><strong>'+escapeHtml(sym)+' · WAIT</strong><b class="wait">در انتظار</b></div><div class="small">'+escapeHtml((item.blocked_reasons||[]).join('؛ ')||item.market_status||'هنوز الگوی معتبر تأیید نشده است')+'</div></article>');continue;}for(const x of signals){const tps=(x.take_profits||[]).map((v,i)=>'TP'+(i+1)+': '+Number(v).toFixed(5)).join(' · ');out.push('<article class="signal-card"><div class="signal-head"><strong>'+escapeHtml(sym)+' · '+escapeHtml(x.direction)+' · '+escapeHtml(x.engine||x.cycle||'')+'</strong><b class="goodText">فعال</b></div><div class="signal-grid"><span>ورود: '+Number(x.entry).toFixed(5)+'</span><span>حد ضرر: '+(x.stop_loss==null?'—':Number(x.stop_loss).toFixed(5))+'</span><span>'+escapeHtml(tps||'هدف ثبت نشده')+'</span><span>اعتبار: '+escapeHtml(x.expires_minutes||'—')+' دقیقه</span></div><div class="small">'+escapeHtml((x.rationale||[]).join('؛ ')||x.confidence_label||'')+'</div></article>');}}$('signalsPageOutput').innerHTML=out.join('')||'<div class="empty">فعلاً سیگنال فعالی وجود ندارد.</div>';}
function renderMarketPages(data){if(!data)return;const symbols=['EURUSD','GBPUSD'];const sym=$('chartSymbol')?.value||'EURUSD',tf=$('chartTimeframe')?.value||'M5',windowSize=Number($('chartWindow')?.value||60);const all=((((data.bars||{})[sym]||{})[tf])||[]);const bars=all.slice(-windowSize);if(bars.length>=2){const vals=bars.flatMap(x=>[Number(x.high),Number(x.low)]).filter(Number.isFinite);const lo=Math.min(...vals),hi=Math.max(...vals),span=Math.max(hi-lo,0.00001),w=700,h=260,step=640/bars.length,candleW=Math.max(2,Math.min(9,step*.58));const y=v=>220-(v-lo)/span*185;const shapes=bars.map((b,i)=>{const x=30+i*step+step/2,o=Number(b.open),c=Number(b.close),high=Number(b.high),low=Number(b.low),up=c>=o,top=Math.min(y(o),y(c)),body=Math.max(1.5,Math.abs(y(o)-y(c)));return '<line x1="'+x.toFixed(1)+'" y1="'+y(high).toFixed(1)+'" x2="'+x.toFixed(1)+'" y2="'+y(low).toFixed(1)+'" stroke="'+(up?'#42e0a1':'#ff7187')+'" stroke-width="1.3"/><rect x="'+(x-candleW/2).toFixed(1)+'" y="'+top.toFixed(1)+'" width="'+candleW.toFixed(1)+'" height="'+body.toFixed(1)+'" rx="1" fill="'+(up?'#42e0a1':'#ff7187')+'"/>';}).join('');const last=bars[bars.length-1];$('chartPageOutput').innerHTML='<svg viewBox="0 0 700 260" role="img" aria-label="نمودار شمعی '+sym+' '+tf+'"><line x1="20" y1="220" x2="680" y2="220" stroke="currentColor" opacity=".25"/>'+shapes+'<text x="680" y="16" fill="currentColor" text-anchor="end" font-size="12">'+hi.toFixed(5)+'</text><text x="680" y="246" fill="currentColor" text-anchor="end" font-size="12">'+lo.toFixed(5)+'</text><text x="28" y="246" fill="currentColor" font-size="10">'+escapeHtml(String(bars[0].ts||''))+'</text></svg>';$('chartMeta').textContent=sym+' · '+tf+' · '+bars.length+' کندل شمعی · آخرین بسته‌شدن '+Number(last.close).toFixed(5)+' · زمان '+String(last.ts||'—');}else{$('chartPageOutput').textContent='برای '+sym+' در '+tf+' کندل کافی موجود نیست.';$('chartMeta').textContent='داده کافی نیست.';}
const sr=[];for(const symbol of symbols){for(const frame of ['M15','H1','H4','D1']){const rows=((((data.bars||{})[symbol]||{})[frame])||[]).slice(-80);if(rows.length<10)continue;const highs=rows.map(x=>Number(x.high)).filter(Number.isFinite),lows=rows.map(x=>Number(x.low)).filter(Number.isFinite);const resistance=Math.max(...highs),support=Math.min(...lows);const last=Number(rows[rows.length-1].close);sr.push('<div class="core"><strong>'+symbol+' · '+frame+'</strong><div class="metric"><div><small>حمایت محدوده‌ای</small><b>'+support.toFixed(5)+'</b></div><div><small>مقاومت محدوده‌ای</small><b>'+resistance.toFixed(5)+'</b></div></div><div class="small">آخرین بسته‌شدن: '+last.toFixed(5)+' · دامنه ۸۰ کندل</div></div>');}}$('srPageOutput').innerHTML=sr.join('')||'کندل کافی برای محاسبه سطوح وجود ندارد.';
const events=((data.news||{}).events)||[];$('newsPageOutput').innerHTML=events.length?events.slice(0,50).map(e=>'<div class="news-event"><b>'+escapeHtml(e.name||e.title||'رویداد اقتصادی')+'</b><div class="small">'+escapeHtml(e.currency||e.country||'')+' · '+escapeHtml(e.impact||'نامشخص')+' · '+escapeHtml(e.time||e.event_at||e.event_at_ms||'')+'</div><div class="small">واقعی: '+escapeHtml(e.actual??'—')+' · پیش‌بینی: '+escapeHtml(e.forecast??'—')+' · قبلی: '+escapeHtml(e.previous??'—')+'</div></div>').join(''):'تقویم خبر در snapshot فعلی موجود نیست؛ این وضعیت به‌معنی نبود رویداد نیست.';
const d=data.dxy||{};$('dxyPageOutput').innerHTML='<div class="metric"><div><small>شاخص دلار</small><b>'+escapeHtml(d.value??d.last??d.price??'—')+'</b></div><div><small>روند</small><b>'+escapeHtml(d.trend||'UNKNOWN')+'</b></div><div><small>منبع</small><b>'+escapeHtml(d.source||'—')+'</b></div><div><small>وضعیت</small><b>'+escapeHtml(d.status||'نامشخص')+'</b></div></div><pre>'+escapeHtml(JSON.stringify(d,null,2))+'</pre>';}

$('chartSymbol')?.addEventListener('change',()=>renderMarketPages(snapshot));$('chartTimeframe')?.addEventListener('change',()=>renderMarketPages(snapshot));$('chartWindow')?.addEventListener('change',()=>renderMarketPages(snapshot));
function renderEight(r){const core=r.eight_core||{};const summary=core.summary||core;const pieces=[];
 for(const [sym,item] of Object.entries(r.symbols||{}))pieces.push('<div class="core"><strong>'+escapeHtml(sym)+'</strong><div>'+escapeHtml((item.signals||[]).length+' سیگنال')+'</div><div class="small">'+escapeHtml((item.blocked_reasons||[]).join('؛ ')||item.market_status||'بدون مانع ثبت‌شده')+'</div></div>');
 pieces.push('<div class="core"><strong>Overlay هشت‌هسته‌ای</strong><pre>'+escapeHtml(JSON.stringify(summary,null,2))+'</pre></div>');
 pieces.push('<div class="small">اجرای خودکار معامله: خاموش · حالت پژوهشی: '+escapeHtml(r.comparison_mode||'SHADOW_ONLY')+'</div>');
 return pieces.join('');}
function renderForecast(r){
 const out=[];
 for(const [sym,item] of Object.entries(r.symbols||{})){
  out.push('<div class="core"><strong>'+escapeHtml(sym)+'</strong> · '+escapeHtml(item.state||'WAIT')+' · رژیم: '+escapeHtml((item.regime||{}).state||'نامشخص')+'</div>');
  for(const [h,v] of Object.entries(item.horizons||{})){
   if(!v||!v.status)continue;
   const p=v.probabilities||{};
   const up=Number.isFinite(Number(p.UP))?Number(p.UP)*100:Number(v.model_probability_up_pct);
   const down=Number.isFinite(Number(p.DOWN))?Number(p.DOWN)*100:Number(v.model_probability_down_pct);
   const flat=Number.isFinite(Number(p.FLAT))?Number(p.FLAT)*100:Number(v.model_probability_flat_pct);
   const direction=v.direction|| (Number.isFinite(up)&&Number.isFinite(down)?(up-down>8?'BUY':down-up>8?'SELL':'NEUTRAL'):'نامشخص');
   const interval=v.price_interval_80||[];
   const range=interval.length===2?' · دامنه ۸۰٪: '+Number(interval[0]).toFixed(5)+' تا '+Number(interval[1]).toFixed(5):'';
   out.push('<div class="metric"><div><small>'+escapeHtml(h)+' · جهت</small><b>'+escapeHtml(direction)+'</b></div><div><small>سهم صعود</small><b>'+(Number.isFinite(up)?up.toFixed(1)+'%':'—')+'</b></div><div><small>سهم نزول</small><b>'+(Number.isFinite(down)?down.toFixed(1)+'%':'—')+'</b></div><div><small>خنثی</small><b>'+(Number.isFinite(flat)?flat.toFixed(1)+'%':'—')+'</b></div></div><div class="small">'+escapeHtml(v.status||'پژوهشی')+escapeHtml(range)+'</div>');
  }
 }
 return out.join('')||'<div class="empty">داده کافی برای پیش‌بینی وجود ندارد.</div>';
}

function renderCompositeBrain(brain){
 if(!brain||brain.state!=='AVAILABLE')return '<div class="empty">موتور ترکیبی منتظر پیش‌بینی معتبر آماری یا هوشمند است؛ خروجی ساختگی تولید نمی‌شود.</div>';
 const names={BUY:'تمایل صعودی',SELL:'تمایل نزولی',NEUTRAL:'خنثی',WAIT:'عدم جمع‌بندی'};
 const rows=Object.entries(brain.horizons||{}).map(([h,v])=>'<div class="metric"><div><small>افق '+escapeHtml(h)+'</small><b>'+escapeHtml(names[v.direction]||v.direction)+'</b></div><div><small>سهم صعود</small><b>'+Math.round((v.distribution?.UP||0)*100)+'%</b></div><div><small>سهم نزول</small><b>'+Math.round((v.distribution?.DOWN||0)*100)+'%</b></div><div><small>خنثی</small><b>'+Math.round((v.distribution?.FLAT||0)*100)+'%</b></div></div><div class="small">منابع: '+escapeHtml((v.model_sources||[]).join(' + '))+' · اینرسی: '+(v.inertia_applied?'فعال':'خاموش')+' · '+escapeHtml(v.state)+'</div>').join('');
 return '<div class="core"><strong>جمع‌بندی ۲۴ساعته: '+escapeHtml(names[brain.consensus_24h]||brain.consensus_24h)+'</strong>'+rows+'<p class="small">هسته‌های فنی مستقل: '+escapeHtml(JSON.stringify(brain.technical_evidence||{}))+'</p><p class="small">'+escapeHtml(brain.warning||'پژوهشی و کالیبره‌نشده')+'</p></div>';
}
$('runModels').onclick=()=>{const symbol=$('modelSymbol').value;const item=((lastAnalysis||{}).symbols||{})[symbol]||{};$('modelOutput').innerHTML=renderCompositeBrain(item.predictive_brain||((item.research_forecasts||{}).composite_brain));};
async function diagnostics(){try{const [health,info]=await Promise.all([api('/health'),api('/api/quant/diagnostics')]);status('سرور متصل است',true);$('buildMode').textContent='سرویس: '+health.service+' · اجرای معامله خودکار: خاموش';$('modelReadiness').innerHTML='<pre>'+escapeHtml(JSON.stringify(info.predictive_models,null,2))+'</pre>';$('statusPageOutput').innerHTML='<pre>'+escapeHtml(JSON.stringify(info,null,2))+'</pre>';$('systemInfo').innerHTML='<pre>'+escapeHtml(JSON.stringify(info,null,2))+'</pre>';$('apiOrigin').textContent='مبدأ API: '+(cfg.apiBaseUrl||location.origin)+' · منبع بازار فقط‌خواندنی: '+(info.elia_trade_readonly_source_configured?'تنظیم‌شده':'تنظیم‌نشده');}catch(e){status('اتصال برقرار نیست',false);$('buildMode').textContent=e.message;$('modelReadiness').textContent=e.message;$('systemInfo').textContent=e.message;}}
$('checkServer').onclick=diagnostics;$('healthAgain').onclick=diagnostics;
$('loadLedger').onclick=async()=>{try{const r=await api('/api/quant/ledger/metrics');show('ledgerOutput',r);}catch(e){show('ledgerOutput','دفتر ارزیابی در دسترس نیست: '+e.message);}};

function ledgerIds(){try{return JSON.parse(localStorage.getItem('elia_quant_ledger_ids')||'[]');}catch(_){return [];}}
function refreshLedgerSelect(){
 const ids=ledgerIds();$('ledgerForecastId').innerHTML=ids.length?ids.map(x=>'<option value="'+escapeHtml(x.id)+'">'+escapeHtml(x.symbol+' · '+x.horizon+' · '+x.id.slice(0,8))+'</option>').join(''):'<option value="">هنوز پیش‌بینی ثبت نشده</option>';
}
$('saveLedgerKey').onclick=()=>{const key=$('ledgerKey').value.trim();if(!key){localStorage.removeItem('elia_quant_ledger_key');show('systemInfo','کلید دفتر از این گوشی پاک شد.');return;}localStorage.setItem('elia_quant_ledger_key',key);$('ledgerKey').value='';show('systemInfo','کلید دسترسی دفتر فقط روی همین گوشی ذخیره شد.');};
$('recordForecasts').onclick=async()=>{
 try{
  if(!lastForecast)throw new Error('ابتدا پیش‌بینی احتمالاتی ۲۴ساعته را اجرا کن.');
  const key=localStorage.getItem('elia_quant_ledger_key');if(!key)throw new Error('ابتدا کلید دفتر ارزیابی را در تنظیمات وارد کن.');
  const saved=ledgerIds();const created=[];
  for(const symbol of ['EURUSD','GBPUSD']){
   const item=((lastForecast.symbols||{})[symbol]||{});const h=(item.horizons||{})['24h'];
   if(!h||h.model_probability_down_pct===undefined)continue;
   const q=((snapshot||{}).quotes||{})[symbol]||{};
   const bid=Number(q.bid),ask=Number(q.ask);
   if(!(bid>0&&ask>=bid))continue;
   const probs={DOWN:Number(h.model_probability_down_pct)/100,
                FLAT:Number(h.model_probability_flat_pct)/100,
                UP:Number(h.model_probability_up_pct)/100};
   const total=probs.DOWN+probs.FLAT+probs.UP;
   if(!(total>0))continue;
   Object.keys(probs).forEach(k=>probs[k]/=total);
   const payload={symbol,cycle:'SWING',horizon:'24h',reference_price:Number(item.last_close),
      probabilities:probs,model_versions:{forecast_engine:lastForecast.engine||'unknown'},
      spread_pips:(ask-bid)/0.0001,slippage_pips:0};
   const result=await api('/api/quant/ledger/record',{payload});
   created.push({id:result.id,symbol,horizon:'24h'});
  }
  if(!created.length)throw new Error('برای ثبت باید پیش‌بینی ۲۴ساعته و bid/ask معتبر در snapshot موجود باشد.');
  const merged=[...saved,...created];localStorage.setItem('elia_quant_ledger_ids',JSON.stringify(merged.slice(-100)));
  refreshLedgerSelect();show('ledgerOutput','ثبت شد: '+created.map(x=>x.symbol+' · '+x.id).join('\n'));
  activeTab('history');
 }catch(e){show('ledgerOutput','خطا در ثبت: '+e.message);}
};
$('resolveForecast').onclick=async()=>{
 try{
  const id=$('ledgerForecastId').value;const value=Number($('outcomeReturn').value);
  if(!id)throw new Error('ابتدا یک شناسه پیش‌بینی انتخاب کن.');
  if(!Number.isFinite(value))throw new Error('بازده واقعی باید عدد معتبر باشد؛ مثلاً 0.001 یا -0.0008.');
  const result=await api('/api/quant/ledger/'+encodeURIComponent(id)+'/resolve',{outcome_return:value});
  show('ledgerOutput',result);$('outcomeReturn').value='';
 }catch(e){show('ledgerOutput','خطا در ثبت نتیجه: '+e.message);}
};

refreshLedgerSelect();

$('copyTemplate').onclick=()=>{$('template').hidden=!$('template').hidden;$('template').textContent=JSON.stringify(sampleTemplate(),null,2);};
window.testNativeNotification=function(){const b=window.FXAndroidBridge;if(!b){alert('اعلان بومی فقط در برنامه اندروید در دسترس است.');return;}try{if(!b.hasNotificationPermission()){b.requestNotificationPermission();alert('اجازه نمایش اعلان را در پنجره اندروید فعال کن؛ سپس دوباره همین دکمه را بزن.');return;}b.showNotification('ELIA QUANT','اعلان‌ها فعال هستند؛ هشدار سیگنال جدید نیز ارسال می‌شود.');}catch(e){alert('اعلان در دسترس نیست: '+e.message);}};
if(cfg.offlineMode){status('پیش‌نمایش آفلاین',false);$('buildMode').textContent='نسخه پیش‌نمایش آفلاین · برای داده زنده باید نسخه آنلاین و سرور مستقل فعال باشد.';$('modelReadiness').textContent='اتصال سرور تنظیم نشده است.';$('systemInfo').textContent='بدون اتصال سرور، هیچ پیش‌بینی زنده یا سیگنال معاملاتی تولید نمی‌شود.';$('apiOrigin').textContent='API: پیکربندی نشده';}
else {diagnostics();loadLatestMarketData();loadLatestAutomaticSignals();loadSignalHistory();loadScanHistory();}
})();