(function(){
'use strict';
const $=id=>document.getElementById(id);
function setAgentHTML(target,html){const node=typeof target==='string'?$(target):target;if(!node||!node.isConnected)return false;node.innerHTML=String(html??'');return true;}
function setAgentText(target,value){const node=typeof target==='string'?$(target):target;if(!node||!node.isConnected)return false;node.textContent=String(value??'');return true;}
let snapshot=null,lastAnalysis=null,lastForecast=null,lastAnalysisAtMs=null,lastMarketReport=null;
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
function fmtPrice(symbol,value){return Number(value).toFixed(symbol==='USDJPY'?3:5);}
function escapeHtml(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function status(text,good){$('connection').textContent=text;$('connection').className='pill '+(good?'good':'bad');}
function activeTab(name){
 const panels=Array.from(document.querySelectorAll('main [data-panel]'));
 const buttons=Array.from(document.querySelectorAll('.tabs [data-tab]'));
 if(!panels.some(panel=>panel.dataset.panel===name))return false;
 buttons.forEach(button=>{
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
 if(name==='workspace-agent')loadWorkspaceAgent(true).catch(()=>{});
 if(name==='history'){loadSignalHistory().catch(()=>{});renderAutoArchivedSignals();}
 if(name==='workspace-history')loadWorkspaceAgent(true).catch(()=>{});
 if(name==='scan-history')loadScanHistory().catch(()=>{});
 return true;
}
window.eliaQuantNavigate=activeTab;
const entryScreen=$('eliaQuantEntry'),entryButton=$('qdEnter');
if(entryScreen&&entryButton){entryButton.addEventListener('click',()=>{entryScreen.hidden=true;document.body.classList.remove('elia-entry-open');try{sessionStorage.setItem('eliaQuantEntrySeen','1')}catch(_){}});document.body.classList.add('elia-entry-open');}

const tabBar=document.querySelector('.tabs');
const scalpRefresh=$('refreshScalping');if(scalpRefresh)scalpRefresh.addEventListener('click',loadScalping);
if(tabBar){
 tabBar.addEventListener('click',event=>{
  const target=event.target;
  const button=target&&typeof target.closest==='function'?target.closest('button[data-tab]'):null;
  if(!button||!tabBar.contains(button))return;
  event.preventDefault();
  activeTab(button.dataset.tab);
  const selectedPanel=document.querySelector('main [data-panel="'+button.dataset.tab+'"]');
  if(selectedPanel)selectedPanel.scrollIntoView({behavior:'smooth',block:'start'});
  if(button.dataset.tab==='scalping')loadScalping();
 });
 tabBar.querySelectorAll('button[data-tab]').forEach(button=>{
  button.type='button';
  button.addEventListener('keydown',event=>{
   if(event.key==='Enter'||event.key===' '){event.preventDefault();activeTab(button.dataset.tab);}
  });
 });
}
const homePageGrid=document.querySelector('.home-page-grid');
if(homePageGrid){
 homePageGrid.addEventListener('click',event=>{
  const tile=event.target&&event.target.closest?event.target.closest('button[data-home-tab]'):null;
  if(!tile||!homePageGrid.contains(tile))return;
  event.preventDefault();
  const name=tile.dataset.homeTab;
  if(activeTab(name)){
   const panel=document.querySelector('main [data-panel="'+name+'"]');
   if(panel)panel.scrollIntoView({behavior:'smooth',block:'start'});
  }
 });
}
const historyQuickButton=$('historyQuickButton');
if(historyQuickButton)historyQuickButton.addEventListener('click',()=>{activeTab('history');const panel=$('panel-history');if(panel)panel.scrollIntoView({behavior:'smooth',block:'start'});});
activeTab(document.querySelector('.tabs [data-tab].active')?.dataset.tab||'analysis');
document.documentElement.dataset.quantNavigation='ready';
(()=>{const picker=$('eliaThemeSelect');if(!picker)return;const allowed=['dark-pro','midnight-blue','light-premium','quant-draw'];let saved='quant-draw';try{saved=localStorage.getItem('elia_quant_home_theme_v1')||localStorage.getItem('elia_trade_theme')||saved}catch(_){}const apply=value=>{const theme=allowed.includes(value)?value:'quant-draw';document.body.dataset.theme=theme;picker.value=theme;const meta=document.querySelector('meta[name="theme-color"]');if(meta)meta.content=theme==='light-premium'?'#f1f5fa':theme==='midnight-blue'?'#071426':theme==='quant-draw'?'#050b17':'#090909';try{localStorage.setItem('elia_quant_home_theme_v1',theme);localStorage.setItem('elia_trade_theme',theme)}catch(_){}};apply(saved);picker.addEventListener('change',()=>apply(picker.value));})();
let marketFetchInFlight=false,autoSignalFetchInFlight=false,historyFetchInFlight=false;
let historyPrimed=false;
const MARKET_HISTORY_KEY='elia_quant_market_history_v1';
function marketBarTime(bar){
 const raw=bar&&(bar.ts??bar.timestamp_ms??bar.time_ms??bar.time??bar.timestamp);
 const n=Number(raw);
 if(Number.isFinite(n)&&n>0)return n<1e11?n*1000:n;
 const parsed=Date.parse(String(raw??''));
 return Number.isFinite(parsed)?parsed:0;
}
function mergeMarketHistory(previous,incoming){
 const merged={...(previous||{}),...(incoming||{})};
 const oldBars=(previous||{}).bars||{},newBars=(incoming||{}).bars||{};
 merged.bars={...oldBars,...newBars};
 for(const symbol of new Set([...Object.keys(oldBars),...Object.keys(newBars)])){
  const oldFrames=oldBars[symbol]||{},newFrames=newBars[symbol]||{};
  merged.bars[symbol]={...oldFrames,...newFrames};
  for(const tf of new Set([...Object.keys(oldFrames),...Object.keys(newFrames)])){
   const combined=[...(Array.isArray(oldFrames[tf])?oldFrames[tf]:[]),...(Array.isArray(newFrames[tf])?newFrames[tf]:[])];
   const unique=new Map();
   for(const bar of combined){
    if(!bar||typeof bar!=='object')continue;
    const time=marketBarTime(bar);
    const key=time?String(time):[bar.open,bar.high,bar.low,bar.close].join('|');
    if(key!=='|||')unique.set(key,bar);
   }
   merged.bars[symbol][tf]=Array.from(unique.values()).sort((a,b)=>marketBarTime(a)-marketBarTime(b)).slice(-1200);
  }
 }
 if(previous?.dxy?.bars?.length||incoming?.dxy?.bars?.length){
  const dxyOld=(previous?.dxy?.bars)||[],dxyNew=(incoming?.dxy?.bars)||[];
  const byTime=new Map();
  [...dxyOld,...dxyNew].forEach(bar=>{if(bar&&typeof bar==='object'){const t=marketBarTime(bar);byTime.set(t||JSON.stringify(bar),bar);}});
  merged.dxy={...(previous?.dxy||{}),...(incoming?.dxy||{}),bars:Array.from(byTime.values()).sort((a,b)=>marketBarTime(a)-marketBarTime(b)).slice(-1200)};
 }
 return merged;
}
function saveMarketHistory(data){
 try{
  const compact={bars:{},dxy:data?.dxy||{},saved_at_ms:Date.now()};
  for(const [symbol,frames] of Object.entries(data?.bars||{})){
   compact.bars[symbol]={};
   for(const [tf,rows] of Object.entries(frames||{}))compact.bars[symbol][tf]=Array.isArray(rows)?rows.slice(-1200):[];
  }
  if(compact.dxy?.bars)compact.dxy={...compact.dxy,bars:compact.dxy.bars.slice(-1200)};
  localStorage.setItem(MARKET_HISTORY_KEY,JSON.stringify(compact));
 }catch(_){/* Browser storage can be unavailable or full; server history remains authoritative. */}
}
function readMarketHistory(){
 try{const saved=JSON.parse(localStorage.getItem(MARKET_HISTORY_KEY)||'null');return saved&&saved.bars? saved:null;}catch(_){return null;}
}

const CHART_CACHE_KEY='elia_quant_chart_cache_v1';
const CHART_CACHE_SYMBOLS=['EURUSD','GBPUSD','USDJPY'],CHART_CACHE_TFS=['M5','M15','H1','H4','D1'];
const TF_MS={M5:300000,M15:900000,H1:3600000,H4:14400000,D1:86400000};
function validBar(b){return b&&typeof b==='object'&&[b.open,b.high,b.low,b.close].every(v=>Number.isFinite(Number(v)))&&Number(b.low)>0&&marketBarTime(b)>0;}
function compactBar(b){return {ts:marketBarTime(b),open:Number(b.open),high:Number(b.high),low:Number(b.low),close:Number(b.close)};}
function unionBars(a,b){const m=new Map();for(const x of [...(a||[]),...(b||[])]){if(validBar(x)){const t=marketBarTime(x);m.set(t,x);}}return Array.from(m.values()).sort((p,q)=>marketBarTime(p)-marketBarTime(q));}
function readChartCache(){try{const c=JSON.parse(localStorage.getItem(CHART_CACHE_KEY)||'null');return c&&c.bars&&typeof c.bars==='object'?c:{bars:{}};}catch(_){return {bars:{}};}}
/* Historical candle cache: only genuine candles received from the server are stored; nothing is generated. */
function cacheChartBars(data){
 if(!data)return;
 let cache=readChartCache(),changed=false;
 const put=(key,rows)=>{const fresh=(rows||[]).filter(validBar);if(!fresh.length)return;const merged=unionBars(cache.bars[key],fresh.map(compactBar)).slice(-300);cache.bars[key]=merged;changed=true;};
 for(const sym of CHART_CACHE_SYMBOLS)for(const tf of CHART_CACHE_TFS)put(sym+'|'+tf,(((data.bars||{})[sym]||{})[tf]));
 put('DXY|H1',(data.dxy||{}).bars);
 if(!changed)return;
 cache.saved_at_ms=Date.now();
 for(const keep of [300,120,40]){
  try{localStorage.setItem(CHART_CACHE_KEY,JSON.stringify(cache));return;}catch(_){for(const k of Object.keys(cache.bars))cache.bars[k]=cache.bars[k].slice(-keep);}
 }
}
function cachedBars(key){return (readChartCache().bars||{})[key]||[];}
function chartBarsFor(key,liveBars){return unionBars(cachedBars(key),liveBars);}
function marketClosedInfo(lastMs,tf,now){
 now=now||Date.now();
 const d=new Date(now),day=d.getUTCDay(),hr=d.getUTCHours()+d.getUTCMinutes()/60;
 const weekend=day===6||(day===5&&hr>=22)||(day===0&&hr<22);
 const age=lastMs?now-lastMs:Infinity;
 const limit=Math.max(3*(TF_MS[tf]||3600000),3*3600000);
 if(weekend)return {closed:true,reason:'weekend',lastMs};
 if(lastMs&&age>limit)return {closed:true,reason:age>20*3600000?'holiday':'stale',lastMs};
 return {closed:false,reason:'live',lastMs};
}
function closedLabel(info){
 const when=info.lastMs?new Date(info.lastMs).toLocaleString('fa-IR'):'نامشخص';
 const head=info.reason==='weekend'?'بازار بسته است (آخر هفته)':info.reason==='holiday'?'بازار بسته یا تعطیل است':'داده زنده در دسترس نیست';
 return head+' · نمایش آخرین داده موجود · آخرین کندل: '+when+' · کندل یا قیمت جدید ساخته نشده است.';
}
function renderClosedBanner(id,info,count){
 const el=id&&$(id);if(!el)return;
 if(info.closed&&count){el.hidden=false;el.textContent=closedLabel(info);}else{el.hidden=true;el.textContent='';}
}

function snapshotFromChartCache(){
 const c=readChartCache().bars||{},out={bars:{},dxy:{}};let any=false;
 for(const [key,rows] of Object.entries(c)){const [sym,tf]=key.split('|');if(!rows||!rows.length)continue;any=true;if(sym==='DXY')out.dxy={bars:rows};else{(out.bars[sym]=out.bars[sym]||{})[tf]=rows;}}
 return any?out:null;
}

async function loadScalping(){
 const output=$('scalpingOutput'),history=$('scalpingHistory');
 if(!output)return;
 try{
  const [latest,health,open,closed]=await Promise.all([
   api('/api/quant/scalping/latest'),api('/api/quant/scalping/health'),
   api('/api/quant/scalping/open'),api('/api/quant/scalping/closed?limit=30')
  ]);
  const symbols=latest.symbols||{};
  const rows=Object.entries(symbols).map(([pair,item])=>{
   const d=item.decision||{},t=d.target||{},reason=(d.reason_codes||[]).join(', ')||'بدون دلیل ثبت‌شده';
   return '<div class="core"><strong>'+escapeHtml(pair)+' · '+escapeHtml(d.action||'WAIT')+' · '+escapeHtml(item.signal_status||'WAIT')+'</strong><div class="row"><b>اطمینان: '+(d.confidence==null?'—':(Number(d.confidence)*100).toFixed(1)+'٪')+'</b><span>معاملات باز: '+escapeHtml(item.open_count??0)+'</span></div><div class="small">علت: '+escapeHtml(reason)+'</div><div class="small">TP: '+(t.tp_pips==null?'—':Number(t.tp_pips).toFixed(1)+' pip')+' · SL: '+(t.sl_pips==null?'—':Number(t.sl_pips).toFixed(1)+' pip')+' · اسپرد: '+(d.ctx_snapshot?.spread_pips??'—')+'</div><div class="small">مدل احتمال معتبر: '+(item.model_probability_available?'موجود':'در دسترس نیست؛ رأی اسکالپ صادر نمی‌شود')+'</div></div>';
  }).join('');
  const m=health.summary||{};
  $('scalpingHealth').textContent='نمونه بسته‌شده: '+(m.n||0)+' · Expectancy: '+(m.expectancy_pips??'—')+' pip · وضعیت: '+(health.healthy?'قابل ارزیابی':'نیازمند نمونه بیشتر/اصلاح');
  output.innerHTML='<div class="small">وضعیت انتشار: '+escapeHtml(latest.release_status||'WAITING_FOR_VALIDATED_SETUP')+' · کانال: سیگنال مشورتی آزمایشی · اجرای خودکار و سفارش بروکر غیرفعال</div>'+(rows||'<div class="empty">هنوز تصمیم اسکالپ ثبت نشده است.</div>');
  const items=closed.items||[];
  history.innerHTML='<h3>تاریخچه بسته‌شده</h3>'+(items.length?items.slice().reverse().map(x=>'<div class="core"><b>'+escapeHtml(x.pair)+' · '+escapeHtml(x.direction)+' · '+escapeHtml(x.status)+'</b><div class="small">ورود: '+Number(x.entry).toFixed(x.pair==='USDJPY'?3:5)+' · خروج: '+(x.close_price==null?'—':Number(x.close_price).toFixed(x.pair==='USDJPY'?3:5))+' · سود/زیان: '+(x.pnl_pips??'—')+' pip · MFE/MAE: '+Number(x.mfe_pips||0).toFixed(1)+' / '+Number(x.mae_pips||0).toFixed(1)+'</div></div>').join(''):'<div class="empty">هنوز معامله فرضی بسته‌شده‌ای ثبت نشده است.</div>');
 }catch(e){output.textContent='داده موتور اسکالپ در دسترس نیست: '+e.message;}
}
async function loadNewsIntelligence(){
 try{
  const r=await api('/api/quant/news-intelligence/latest');
  const phases=r.phases||{};
  const names={PRE_NEWS:'پایش پیش از خبر',FREEZE:'پنجره توقف ریسک',POST_NEWS:'تحلیل پس از خبر',OUTSIDE:'خارج از پنجره خبر'};
  const actions={IDLE:'بدون رویداد فعال',WATCH:'پایش؛ داده/تأیید کافی نیست',FREEZE:'توقف ریسک در پنجره خبر',RESEARCH_CANDIDATE_PRE:'نامزد پیش‌خبر',PRE_NEWS_DIRECTIONAL_WATCH:'پایش جهت پیش‌خبر با OFI واقعی',WATCH_OFI_UNAVAILABLE_OR_UNCONFIRMED:'انتظار؛ OFI واقعی در دسترس نیست یا تأیید نشده',WAIT_FOR_SPIKE:'انتظار برای اسپایک',WAIT_FOR_POST_SPIKE_CONFIRMATION:'انتظار تا T+5 برای تأیید اسپایک',MONITOR_POST_RELEASE:'پایش حرکت پس از انتشار خبر',RETRACE_SETUP:'فرصت اصلاح در پنجره طلایی T+5 تا T+20',CONTINUATION_SETUP:'ادامه روند پس از خبر تأیید شد',CONTINUATION_MONITOR:'پایش ادامه روند؛ پنجره اصلاح بسته است',RETRACE_WINDOW_CLOSED:'پنجره ورود اصلاحی بسته شد',WAIT_FOR_RETRACE_CONFIRMATION:'انتظار برای تأیید اصلاح',ANALYZE_POST_NEWS:'تحلیل اصلاح و ادامه',WAIT_RETRACE:'انتظار برای اصلاح',RESEARCH_CANDIDATE_RETRACE:'نامزد اصلاح',RESEARCH_CANDIDATE_CONTINUATION:'نامزد ادامه'};
  const rows=Object.entries(phases).map(([symbol,x])=>{
   const p=x.prediction||{},sp=x.spike||{},plan=x.entry_plan||{};
   const detail=x.phase==='PRE_NEWS'?'OFI z: '+(p.ofi_z??'—')+' · همسویی: '+(p.agreement??'—')+' · داده OFI: '+(p.ofi_data_state||'نامشخص')+' · تیک دریافت‌شده: '+(x.tick_rows_received??0):
    x.phase==='POST_NEWS'?'اسپایک: '+(sp.spike_pips??'—')+' pip · نسبت ATR: '+(sp.spike_atr_ratio??'—')+' · اصلاح: '+(plan.retrace_pct==null?'—':(plan.retrace_pct*100).toFixed(0)+'٪')+' · OU z: '+(plan.ou_z??'—')+' · Hawkes: '+(plan.hawkes_intensity??'—')+' · پنجره: '+(x.window_state||'—')+' · سورپرایز: '+(x.surprise_state||plan.surprise_state||'ناموجود'):
    (x.reason||'');
   return '<div class="core"><strong>'+escapeHtml(symbol)+' · '+escapeHtml(names[x.phase]||x.phase||'نامشخص')+'</strong><div class="row"><b>'+escapeHtml(actions[x.action]||x.action||'در انتظار')+'</b><span>'+escapeHtml(x.event_name||x.event_currency||'رویداد خبری')+'</span></div><div class="small">'+escapeHtml(detail)+'</div><div class="small">زمان نسبت به خبر: '+(x.delta_min==null?'—':escapeHtml(x.delta_min)+' دقیقه')+' · '+escapeHtml(x.event_time_utc||'')+'</div></div>';
  }).join('');
  $('newsIntelligenceOutput').innerHTML='<div class="small">وضعیت: '+escapeHtml(r.state||'SHADOW_RESEARCH')+' · شناسه: '+escapeHtml(r.engine_id||'NEWS-INTELLIGENCE-2')+' · بدون رأی معاملاتی و بدون تغییر سیگنال پایه</div>'+(rows||'<div class="empty">هنوز رویداد پراثر فعالی در پنجره زمانی مدل نیست.</div>')+'<div class="small">توجه: OFI واقعی فقط با حجم Bid/Ask تیک قابل محاسبه است؛ در نبود این داده، موتور سیگنال پیش‌خبر ساختگی نمی‌سازد. تمام خروجی‌ها پژوهشی‌اند.</div>';
 }catch(e){
  const node=$('newsIntelligenceOutput');if(node)node.textContent='گزارش موتور خبر در دسترس نیست: '+e.message;
 }
}
async function loadObserverReport(){
 try{
  const r=await api('/api/quant/observer/report');
  $('observerSummary').textContent='نامزدها: '+r.candidate_count+' · تعیین‌تکلیف‌شده: '+r.resolved_count+' · در انتظار: '+r.unresolved_count;
  const groups=(r.outcomes_by_decision||[]).map(x=>'<div class="row"><b>'+escapeHtml(x.decision)+' / '+escapeHtml(x.outcome||'در انتظار')+'</b><span>'+escapeHtml(x.count)+' مورد · MFE '+(x.avg_mfe_pips==null?'—':Number(x.avg_mfe_pips).toFixed(1))+' pip · MAE '+(x.avg_mae_pips==null?'—':Number(x.avg_mae_pips).toFixed(1))+' pip</span></div>').join('');
  const metaPerf=(r.meta_controller_performance||[]).map(x=>'<div class="row"><b>Meta · '+escapeHtml(x.decision)+'</b><span>'+escapeHtml(x.candidates)+' نامزد · تعیین‌تکلیف '+escapeHtml(x.resolved)+' · TP-first '+escapeHtml(x.tp_first)+' · SL-first '+escapeHtml(x.sl_first)+' · timeout '+escapeHtml(x.timeouts)+'</span></div>').join('');
  const engines=(r.engine_breakdown||[]).map(x=>'<div class="row"><b>'+escapeHtml(x.engine)+' · '+escapeHtml(x.cycle)+' · '+escapeHtml(x.decision)+'</b><span>'+escapeHtml(x.count)+' مورد · TP-first '+escapeHtml(x.tp_first)+' · SL-first '+escapeHtml(x.sl_first)+' · timeout '+escapeHtml(x.timeouts)+'</span></div>').join('');
  const cal=r.calibrator||{},calRows=(cal.by_engine||[]).map(x=>'<div class="row"><b>'+escapeHtml(x.engine)+'</b><span>'+escapeHtml(x.samples)+' نمونه · Brier خارج‌نمونه '+(x.holdout_brier==null?'—':Number(x.holdout_brier).toFixed(4))+'</span></div>').join('');
  const vetoRows=(r.veto_effectiveness||[]).map(x=>'<div class="row"><b>'+escapeHtml(x.reason)+'</b><span>'+escapeHtml(x.candidates)+' نامزد · بعد از وتو TP-first '+(x.tp_first_rate_pct==null?'—':Number(x.tp_first_rate_pct).toFixed(1)+'٪')+' · TP '+escapeHtml(x.tp_first)+' / SL '+escapeHtml(x.sl_first)+'</span></div>').join('');
  const candidates=(r.recent_candidates||[]).map(x=>'<div class="row"><b>'+escapeHtml(x.symbol)+' · '+escapeHtml(x.engine)+' · '+escapeHtml(x.direction)+' · '+escapeHtml(x.decision)+'</b><span>امتیاز '+(x.score==null?'—':Number(x.score).toFixed(2))+' · p(win) '+(x.calibrated_p_win==null?'نیازمند نمونه بیشتر':(Number(x.calibrated_p_win)*100).toFixed(1)+'٪')+' · '+escapeHtml(x.outcome||'باز/در انتظار')+'</span></div>').join('');
  $('observerOutput').innerHTML='<div class="metric"><div><small>کل نامزدها</small><b>'+r.candidate_count+'</b></div><div><small>نتیجه‌دار</small><b>'+r.resolved_count+'</b></div><div><small>کالیبراسیون</small><b>'+escapeHtml(cal.state||'NOT_CALIBRATED')+'</b></div><div><small>موتورهای کالیبره</small><b>'+(cal.by_engine||[]).length+'</b></div></div><h3>نتیجه بر اساس تصمیم Meta</h3>'+(groups||'<div class="small">هنوز نتیجه‌ای ثبت نشده است؛ سامانه در حال جمع‌آوری داده است.</div>')+'<h3>ارزیابی مستقل Meta</h3>'+(metaPerf||'<div class="small">هنوز داده‌ای برای ارزیابی Meta ثبت نشده است.</div>')+'<h3>عملکرد مستقل موتور و چرخه</h3>'+(engines||'<div class="small">هنوز داده کافی وجود ندارد.</div>')+'<h3>اثربخشی هر وتو در نامزدهای ردشده</h3>'+(vetoRows||'<div class="small">هنوز نتیجهٔ فرضی برای ارزیابی وتوها ثبت نشده است.</div>')+'<h3>کالیبراسیون مستقل هر موتور</h3>'+(calRows||'<div class="small">تا رسیدن هر موتور به ۱۰۰ نتیجه قطعی TP/SL، احتمال کالیبره‌شده نمایش داده نمی‌شود.</div>')+'<h3>آخرین نامزدها و احتمال کالیبره‌شده</h3>'+(candidates||'<div class="small">نامزدی ثبت نشده است.</div>')+'<p class="small">کالیبراسیون به تفکیک موتور و با تقسیم زمانی ۸۰٪ آموزش و ۲۰٪ ارزیابی خارج‌نمونه انجام می‌شود؛ حداقل ۱۰۰ نتیجه قطعی TP/SL و وجود هر دو کلاس در هر دو بخش لازم است. هیچ احتمال کالیبره‌شده‌ای برای sizing یا معامله خودکار استفاده نمی‌شود. ارزیابی فرضی از قیمت Bid/Ask است؛ اگر ترتیب برخورد حد ضرر و هدف بین دو به‌روزرسانی نامعلوم باشد، حد ضرر مقدم فرض می‌شود.</p>';
 }catch(e){$('observerOutput').textContent='گزارش ELIA SIGNAL AUDITOR در دسترس نیست: '+e.message;}
}
$('refreshObserver')?.addEventListener('click',loadObserverReport);
async function loadScanHistory(){try{const result=await api('/api/quant/scans/history?limit=100');const rows=result.items||[];$('scanHistoryOutput').innerHTML=rows.map(x=>'<div class="history-item"><div class="history-head"><b>'+escapeHtml(x.status)+'</b><span>'+escapeHtml(x.signal_count)+' سیگنال</span></div><div class="history-meta">'+escapeHtml(new Date(x.created_ms).toLocaleString('fa-IR'))+' · '+escapeHtml(x.summary?.symbols?.EURUSD?.status||'')+' / '+escapeHtml(x.summary?.symbols?.GBPUSD?.status||'')+' / '+escapeHtml(x.summary?.symbols?.USDJPY?.status||'')+'</div></div>').join('')||'هنوز چرخه‌ای در سرور ثبت نشده است.';}catch(e){$('scanHistoryOutput').textContent='تاریخچه اسکن سرور در دسترس نیست: '+e.message;}}
async function loadSignalHistory(){
 if(historyFetchInFlight||document.hidden)return;
 historyFetchInFlight=true;
 try{
  const result=await api('/api/quant/signals/history?limit=100');
  const items=result.items||[],events=result.events||[];
  $('signalHistorySummary').textContent='کل ثبت‌شده: '+result.total+' · باز: '+result.open+' · هشدارهای برگشت: '+events.length;
  const labels={OPEN:'باز',TP1:'هدف اول',TP2:'هدف دوم',TP3:'هدف سوم',TP1_DONE:'هدف اول کامل شد',TP2_DONE:'هدف دوم کامل شد',TP3_DONE:'هدف سوم کامل شد',TP_DONE:'همه اهداف',SL:'حد ضرر',EXPIRED:'منقضی',INVALIDATED:'باطل‌شده',EXIT_BY_COMMITTEE:'خروج توسط کمیته'};
  const signalCards=items.map(x=>{
   const time=new Date(x.created_ms).toLocaleString('fa-IR');
   const evaluated=x.updated_ms?new Date(x.updated_ms).toLocaleString('fa-IR'):'—';
   const exitPrice=x.outcome_price==null?'—':fmtPrice(x.symbol,x.outcome_price);
   const targets=(x.take_profits||[]).map((v,i)=>'TP'+(i+1)+': '+fmtPrice(x.symbol,v)).join(' · ');
   const exit=x.exit_committee||{},parts=exit.components||{},h=parts.hurst||{},ou=parts.ou||{},div=parts.divergence||{},atr=parts.atr_chandelier||{};
   const exitLine=exit.version?'<div class="small exit-action '+escapeHtml(exit.severity||'')+'">کمیته خروج · '+escapeHtml(exit.action_label_fa||exit.action||exit.state||'—')+' · امتیاز '+Number(exit.score||0)+'/6 · Hurst '+(h.value==null?'—':Number(h.value).toFixed(2))+' · OU Z '+(ou.z_score==null?'—':Number(ou.z_score).toFixed(2))+' · واگرایی '+Number(div.confirmed_timeframes||0)+'/3 · حد ضرر پیشنهادی '+(atr.candidate_stop==null?'—':fmtPrice(x.symbol,atr.candidate_stop))+(exit.news_priority?' · اولویت خبر مهم':'')+(exit.manual_execution_required?' · اقدام دستی لازم است':'')+'</div>':'';
   return '<article class="signal-card"><div class="signal-head"><strong>'+escapeHtml(x.symbol)+' · '+escapeHtml(x.direction)+' · '+escapeHtml(x.cycle)+'</strong><b class="'+(x.status==='SL'||x.status==='INVALIDATED'||x.status==='EXIT_BY_COMMITTEE'?'badText':x.status==='OPEN'?'wait':'goodText')+'">'+escapeHtml(labels[x.status]||x.status)+'</b></div><div class="motor-line">'+motorBadge(x)+'<span class="small">'+escapeHtml(x.source||'BASE_ENGINE')+'</span></div>'+observerBadges(x)+'<div class="signal-grid"><span>ورود: '+fmtPrice(x.symbol,x.entry)+'</span><span>حد ضرر: '+(x.stop_loss==null?'—':fmtPrice(x.symbol,x.stop_loss))+'</span><span>'+escapeHtml(targets||'هدف ثبت نشده')+'</span><span>موتور: '+escapeHtml(x.engine)+'</span></div>'+exitLine+'<div class="small">ثبت: '+escapeHtml(time)+' · آخرین ارزیابی: '+escapeHtml(evaluated)+' · قیمت ارزیابی: '+escapeHtml(exitPrice)+(x.reason?' · '+escapeHtml(x.reason):'')+'</div></article>';
  }).join('');
  const eventLabels={REVERSAL_WATCH:'هشدار احتمال برگشت روند',REVERSAL_CONFIRMED:'برگشت روند تأیید شد · سیگنال قبلی باطل شد',EXIT_NOW:'کمیته خروج · خروج کامل لازم است',EXIT_COMMITTEE_UPDATE:'کمیته خروج · به‌روزرسانی مدیریت سود'};
  const eventCards=events.map(e=>{
   const time=e.created_ms?new Date(e.created_ms).toLocaleString('fa-IR'):'—';
   const directions=(e.previous_direction||'—')+' ← '+(e.proposed_direction||'—'),d=e.details||{},parts=d.components||{},h=parts.hurst||{},ou=parts.ou||{},div=parts.divergence||{};
   const exitDetail=(e.event==='EXIT_NOW'||e.event==='EXIT_COMMITTEE_UPDATE')?' · امتیاز '+Number(d.score||0)+'/6 · Hurst '+(h.value==null?'—':Number(h.value).toFixed(2))+' · OU Z '+(ou.z_score==null?'—':Number(ou.z_score).toFixed(2))+' · واگرایی '+Number(div.confirmed_timeframes||0)+'/3':'';
   return '<article class="signal-card reversal-event"><div class="signal-head"><strong>'+escapeHtml(e.symbol)+' · '+escapeHtml(eventLabels[e.event]||e.event)+'</strong><b class="'+(e.event==='REVERSAL_CONFIRMED'||e.event==='EXIT_NOW'?'badText':'wait')+'">'+(e.event==='REVERSAL_CONFIRMED'?'تأیید شد':e.event==='EXIT_NOW'?'خروج لازم':'در حال بررسی')+'</b></div><div class="signal-grid"><span>جهت قبلی ← پیشنهادی: '+escapeHtml(directions)+'</span><span>قیمت بررسی: '+(e.price==null?'—':fmtPrice(e.symbol,e.price))+'</span></div><div class="small">'+escapeHtml(e.message||'')+escapeHtml(exitDetail)+' · '+escapeHtml(time)+'</div></article>';
  }).join('');
  $('signalHistoryList').innerHTML=(signalCards||'<div class="empty">هنوز سیگنال خودکاری ثبت نشده است؛ پس از دریافت داده معتبر، سامانه به‌طور خودکار بررسی می‌کند.</div>')+(eventCards?'<div class="section-title">هشدارهای ابطال و برگشت روند</div>'+eventCards:'');
  const newest=items[0];
  if(newest){
   const previous=localStorage.getItem('elia_quant_last_signal_notice');
   if(!historyPrimed){localStorage.setItem('elia_quant_last_signal_notice',newest.id);historyPrimed=true;}
   else if(previous&&newest.id!==previous){
    const b=window.FXAndroidBridge;
    const fresh=items.filter(x=>x.id!==previous).slice(0,3);
    if(b&&fresh.length){try{if(!b.hasNotificationPermission())b.requestNotificationPermission();fresh.forEach(x=>b.showNotification('ELIA QUANT · '+x.symbol,x.direction+' · '+x.cycle+' · ورود '+fmtPrice(x.symbol,x.entry)));}catch(_){}}
    localStorage.setItem('elia_quant_last_signal_notice',newest.id);
   }
  }
  const seenKey='elia_quant_seen_reversal_event_ids';
  let seen=[];try{seen=JSON.parse(localStorage.getItem(seenKey)||'[]')||[];}catch(_){}
  if(!Array.isArray(seen))seen=[];
  const freshEvents=events.filter(e=>e.id&&!seen.includes(e.id)).slice(0,5);
  if(!localStorage.getItem(seenKey)){seen=events.map(e=>e.id).filter(Boolean);}
  else if(freshEvents.length){
   const b=window.FXAndroidBridge;
   if(b){try{if(!b.hasNotificationPermission())b.requestNotificationPermission();freshEvents.reverse().forEach(e=>{
    const title=e.event==='REVERSAL_CONFIRMED'?'ELIA QUANT · ابطال و برگشت تأیید شد':e.event==='EXIT_NOW'?'ELIA QUANT · کمیته خروج · خروج لازم':e.event==='EXIT_COMMITTEE_UPDATE'?'ELIA QUANT · مدیریت سود و حد ضرر متحرک':'ELIA QUANT · هشدار احتمال برگشت';
    const body=e.symbol+' · '+(e.message||'')+' · امتیاز '+Number((e.details||{}).score||0)+'/6';
    b.showNotification(title,body);
   });}catch(_){}}
   seen=seen.concat(freshEvents.map(e=>e.id));
  }
  localStorage.setItem(seenKey,JSON.stringify(seen.slice(-150)));
 }catch(e){$('signalHistoryList').textContent='تاریخچه در دسترس نیست: '+e.message;}
 finally{historyFetchInFlight=false;}
}
$('refreshSignalHistory').onclick=loadSignalHistory;
$('refreshAllHistory')?.addEventListener('click',async()=>{await Promise.allSettled([loadSignalHistory(),loadScanHistory(),loadWorkspaceAgent(true)]);renderAutoArchivedSignals();});
$('scanMarketNow')?.addEventListener('click',async()=>{
 const button=$('scanMarketNow'),label=$('scanNowStatus');
 if(!button||button.disabled)return;
 button.disabled=true;button.textContent='در حال بررسی بازار…';label.textContent='دریافت آخرین تحلیل هشت هسته';
 try{
  const result=await api('/api/quant/scan-now',{});
  if(!result.analysis)throw new Error('تحلیل جدید از سرور دریافت نشد.');
  lastAnalysis=result.analysis;lastAnalysisAtMs=Number(result.updated_at_ms)||Date.now();
  renderAnalysis(lastAnalysis);
  renderSignalDiagnostics(lastAnalysis,lastAnalysisAtMs);
  $('eightCoreOutput').innerHTML=renderEight(lastAnalysis);
  renderSignalPage(lastAnalysis,lastAnalysisAtMs);
  if(result.forecast){lastForecast=result.forecast;$('forecastOutput').innerHTML=renderForecast(result.forecast);}
  $('scanNowStatus').textContent='بررسی انجام شد · '+new Date(lastAnalysisAtMs).toLocaleTimeString('fa-IR');
  await Promise.all([loadSignalHistory(),loadScanHistory()]);
 }catch(e){label.textContent='خطا: '+e.message;}
 finally{button.disabled=false;button.textContent='بررسی بازار و سیگنال‌یابی';}
});

async function loadLatestAutomaticSignals(){
 if(autoSignalFetchInFlight||document.hidden)return;
 autoSignalFetchInFlight=true;
 try{
  const result=await api('/api/quant/signals/latest');
  if(!result.analysis)return;
  const analysis=result.analysis;
  lastAnalysis=analysis;
  lastAnalysisAtMs=Number(result.updated_at_ms)||Date.now();
  renderAnalysis(analysis);
  renderSignalDiagnostics(analysis,lastAnalysisAtMs);
  $('eightCoreOutput').innerHTML=renderEight(analysis);
  renderSignalPage(analysis,lastAnalysisAtMs);
  if(result.forecast){lastForecast=result.forecast;$('forecastOutput').innerHTML=renderForecast(result.forecast);}
  const composite=Object.entries(analysis.symbols||{}).map(([sym,item])=>'<div class="core"><strong>'+escapeHtml(sym)+' · موتور پیش‌بینی ترکیبی</strong>'+renderCompositeBrain(item.predictive_brain)+'</div>').join('');
  $('forecastPageOutput').innerHTML=renderForecast(result.forecast||{symbols:{}})+composite;
  $('modelOutput').innerHTML=renderCompositeBrain(((analysis.symbols||{})[$('modelSymbol').value]||{}).predictive_brain);
  loadScanHistory();
 }catch(e){ /* First run may still be in progress; the next poll retries. */ }
 finally{autoSignalFetchInFlight=false;}
}
async function loadLatestMarketData(){
 if(marketFetchInFlight||document.hidden)return;
 marketFetchInFlight=true;
 try{
  const result=await api('/api/quant/market-data/latest');
  if(!result.snapshot||!result.snapshot.bars)throw new Error('ساختار داده دریافتی معتبر نیست.');
  const browserHistory=readMarketHistory();
  snapshot=mergeMarketHistory(browserHistory,result.snapshot);
  saveMarketHistory(snapshot);
  const report=result.report||{};lastMarketReport=report;renderMarketPages(snapshot);const parts=[];
  for(const sym of ['EURUSD','GBPUSD','USDJPY']){
   const frames=(report.candles||{})[sym]||{};
   parts.push(sym+': '+['M5','M15','H1','H4','D1'].map(tf=>tf+' '+((((snapshot.bars||{})[sym]||{})[tf]||[]).length||((frames[tf]||{}).count||0))).join(' · '));
  }
  const q=report.fresh_quotes||0;
  const updated=result.updated_at_ms?new Date(result.updated_at_ms).toLocaleTimeString('fa-IR'):'نامشخص';
  const age=Math.max(0,Math.round((result.cache_age_ms||0)/1000));
  const historical=age>Math.max(180,(Number(result.poll_interval_seconds)||60)*3)||q===0;
  $('dataFreshness').innerHTML='<b class="'+(historical?'wait':'goodText')+'">'+(historical?'نمایش تاریخچه معتبر بازار · داده زنده فعلاً در دسترس نیست':'داده بازار زنده و آماده است')+'</b><div class="small">آخرین دریافت سرور: '+escapeHtml(updated)+' · سن آخرین دریافت: '+age+' ثانیه · به‌روزرسانی خودکار هر '+(result.poll_interval_seconds||60)+' ثانیه</div><div class="small">کندل‌های تاریخی حفظ شده‌اند؛ قیمت یا کندل مصنوعی ساخته نمی‌شود.</div><div class="small">کندل آماده: '+(report.ready_timeframes||0)+'/10 · قیمت تازه: '+q+'/2</div><div class="small">'+escapeHtml(parts.join(' | '))+'</div>';
  loadLatestAutomaticSignals();
 }catch(e){
  const saved=readMarketHistory();
  if(saved){
   snapshot=mergeMarketHistory(snapshot,saved);
   renderMarketPages(snapshot);
   $('dataFreshness').innerHTML='<b class="wait">اتصال زنده موقتاً قطع است؛ آخرین تاریخچه ذخیره‌شده نمایش داده می‌شود.</b><div class="small">آخرین ذخیره محلی: '+escapeHtml(new Date(saved.saved_at_ms||Date.now()).toLocaleString('fa-IR'))+' · داده ساختگی تولید نشده است.</div>';
  }else if(snapshotFromChartCache()){
   snapshot=snapshotFromChartCache();renderMarketPages(snapshot);
   $('dataFreshness').innerHTML='<b class="wait">اتصال زنده موقتاً قطع است؛ آخرین کندل‌های ذخیره‌شده نمایش داده می‌شود.</b><div class="small">داده ساختگی تولید نشده است.</div>';
  }else{
   $('dataFreshness').textContent='هنوز تاریخچه‌ای روی این دستگاه ذخیره نشده است؛ پس از اولین دریافت معتبر، نمودارها برای تعطیلات و قطع اتصال نگهداری می‌شوند.';
  }
 }finally{marketFetchInFlight=false;}
}
setInterval(loadLatestMarketData,20000);
setInterval(loadLatestAutomaticSignals,20000);
setInterval(loadSignalHistory,20000);
setInterval(loadScanHistory,60000);
setInterval(()=>{if(!document.hidden&&['workspace-agent','history','workspace-history'].includes(document.body.dataset.activeTab))loadWorkspaceAgent()},30000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){loadLatestMarketData();loadLatestAutomaticSignals();loadSignalHistory();loadScanHistory();if(['workspace-agent','history','workspace-history'].includes(document.body.dataset.activeTab))loadWorkspaceAgent(true);}});



let workspaceAgentBusy=false,workspaceAgentLoadedAt=0;
function workspaceAgentPrice(value,symbol){
 if(value===null||value===undefined||value==='')return '—';
 const n=Number(value);
 return Number.isFinite(n)?fmtPrice(symbol,n):'—';
}
function renderWorkspaceAgent(payload){
 const host=$('workspaceAgentCards'),signalHost=$('workspaceAgentSignalCards');
 if(!host){const status=$('workspaceAgentStatus');if(status)status.textContent='صفحه Agent در این بخش نصب نشده است؛ دریافت API ادامه دارد.';return;}
 const sourceCards=Array.isArray(payload?.cards)?payload.cards:[];
 const now=Date.now();
 const cards=sourceCards.filter(card=>{
  if(!card||!card.facts||typeof card.facts!=='object'||!card.facts.candidate||typeof card.facts.candidate!=='object')return false;
  const candidate=card.facts.candidate;
  let issued=Number(candidate.generated_at_ms||candidate.signal_created_ms||candidate.created_ms||card.generated_at_ms||payload?.generated_at_ms||0);
  if(issued>0&&issued<1e12)issued*=1000;
  const age=now-issued;
  return Number.isFinite(issued)&&issued>0&&age>=-60000&&age<AUTO_SIGNAL_ARCHIVE_DELAY_MS;
 });
 const state=String(payload?.state||'WAIT');
 const age=payload?.age_ms==null?'—':Math.round(Number(payload.age_ms)/1000)+' ثانیه';
 const statusHost=$('workspaceAgentStatus');setAgentText(statusHost,'وضعیت کارت‌ها: '+state+' · چرخه: '+(payload?.run_id??'—')+' · تازگی: '+age+' · زمان تولید: '+(payload?.generated_at_ms?new Date(payload.generated_at_ms).toLocaleString('fa-IR'):'—')+' · اجرای خودکار: غیرفعال');
 const firstFacts=cards.find(x=>x&&x.facts&&typeof x.facts==='object')?.facts||{};
 const dxyNumber=Number(firstFacts.dxy_value);
 const dxyValue=Number.isFinite(dxyNumber)?dxyNumber.toFixed(2):'نامشخص';
 const macroEvents=[...(Array.isArray(firstFacts.high_impact_news)?firstFacts.high_impact_news:[]),...(Array.isArray(firstFacts.high_impact_indicators)?firstFacts.high_impact_indicators:[])].slice(0,5);
 const macroText=macroEvents.length?macroEvents.map(e=>{
  const label=String(e.name||'رویداد مهم'),currency=String(e.currency||'');
  const rawTime=e.event_at_ms,parsedTime=typeof rawTime==='number'?rawTime:Date.parse(String(rawTime||''));
  const stamp=Number.isFinite(parsedTime)?new Date(parsedTime).toLocaleString('fa-IR'):'زمان نامشخص';
  const values=(e.actual!=null?'واقعی '+e.actual:'')+(e.forecast!=null?' · پیش‌بینی '+e.forecast:'')+(e.previous!=null?' · قبلی '+e.previous:'');
  return escapeHtml(currency+' '+label+' · '+stamp+(values?' · '+values:''));
 }).join('<br>'):'در حال حاضر رویداد HIGH با زمان/داده معتبر دریافت نشده است.';
 const contextHost=$('workspaceAgentContext');setAgentHTML(contextHost,'<b>زمینه کلان فقط از داده‌های معتبر DXY و رویدادهای HIGH</b><div class="small">DXY: '+escapeHtml(dxyValue)+' · وضعیت: '+escapeHtml(firstFacts.dxy_status||'نامشخص')+' · منبع: '+escapeHtml(firstFacts.dxy_source||'—')+'</div><div class="small">'+macroText+'</div>');
 if(!cards.length){
  setAgentHTML(host,'<div class="empty">در پنج دقیقه اخیر سیگنال جدیدی از Workspace صادر نشده است؛ کارت‌های قدیمی در تاریخچه WORKSPACE بررسی می‌شوند.</div>');
 }else{
  setAgentHTML(host,cards.map(card=>{
   const f=card.facts&&typeof card.facts==='object'?card.facts:{};
   const symbol=String(card.symbol||'—'),kind=String(card.card_type||'—');
   const trend=f.trend||f.momentum||f.setup||'نامشخص';
   const timeframe=f.timeframe||'—';
   const last=workspaceAgentPrice(f.last_close,symbol);
   const rsi=f.rsi14==null?'RSI14 —':'RSI14 '+Number(f.rsi14).toFixed(1);
   const ema=f.ema21==null?'':'EMA21 '+workspaceAgentPrice(f.ema21,symbol);
   const atr=f.atr14==null?'':'ATR14 '+workspaceAgentPrice(f.atr14,symbol);
   const zones=kind==='FUTURE_TURNING_POINT'
    ?'حمایت تاریخی: '+workspaceAgentPrice(f.recent_support_zone_low,symbol)+' · مقاومت تاریخی: '+workspaceAgentPrice(f.recent_resistance_zone_high,symbol)
    :'';
   const macro=(Array.isArray(f.high_impact_news)?f.high_impact_news.length:0)+(Array.isArray(f.high_impact_indicators)?f.high_impact_indicators.length:0);
   const candidate=f.candidate&&typeof f.candidate==='object'?f.candidate:null;
   const candidateDirection=String(candidate?.direction||'').toUpperCase()==='BUY'?'BUY':'SELL';
   const candidateStamp=workspaceAgentDateTime(candidate?.generated_at_ms||candidate?.signal_created_ms||candidate?.created_ms||candidate?.source_candle_ts||payload?.generated_at_ms);
   const candidateTargets=Array.isArray(candidate?.take_profits)?candidate.take_profits.slice(0,3):[];
   const candidateHtml=candidate?'<article class="wa-signal-ticket '+candidateDirection.toLowerCase()+'"><div class="wa-ticket-head"><strong>'+escapeHtml(symbol)+'</strong><span class="wa-ticket-direction '+candidateDirection.toLowerCase()+'">'+candidateDirection+'</span></div><div class="wa-ticket-time">🕒 '+escapeHtml(candidateStamp)+'</div><div class="wa-ticket-level entry"><small>📍 نقطه ورود</small><b>'+escapeHtml(workspaceAgentPrice(candidate.entry,symbol))+'</b></div><div class="wa-ticket-levels">'+candidateTargets.map((v,i)=>'<div class="wa-ticket-level target"><small>🎯 هدف '+(i+1)+'</small><b>'+escapeHtml(workspaceAgentPrice(v,symbol))+'</b></div>').join('')+'<div class="wa-ticket-level stop"><small>🛑 حد ضرر</small><b>'+escapeHtml(workspaceAgentPrice(candidate.stop_loss,symbol))+'</b></div></div><div class="wa-ticket-foot">رده '+Number(candidate.tier_index||3)+' · '+escapeHtml(candidate.tier||'FORMING')+' · امتیاز شواهد '+escapeHtml(candidate.score??'—')+'/100 · پژوهشی، بدون اجرای خودکار</div></article>':'';
   const archiveKey=candidate?'workspace-agent:'+String(candidate.candidate_id||candidate.id||[symbol,kind,candidate.direction,candidate.entry,candidate.stop_loss,(Array.isArray(candidate.take_profits)?candidate.take_profits:[]).join(',')].join('|')):'';
   const issuedMs=candidate?(candidate.generated_at_ms||candidate.signal_created_ms||candidate.created_ms||candidate.source_candle_ts||payload?.generated_at_ms||''):'';
    const archiveAttrs=candidate?' data-auto-archive="true" data-archive-kind="workspace-agent" data-archive-key="'+escapeHtml(archiveKey)+'" data-signal-created-ms="'+escapeHtml(String(issuedMs))+'"':'';
   return '<article class="card"'+archiveAttrs+'><div class="signal-head"><strong>'+escapeHtml(symbol)+' · '+escapeHtml(kind)+'</strong><b class="wait">'+escapeHtml(card.status||'WAIT')+'</b></div><div class="signal">'+escapeHtml(trend)+'</div><div class="small">بازه: '+escapeHtml(timeframe)+' · آخرین بسته‌شدن: '+escapeHtml(last)+'</div><div class="small">'+escapeHtml([rsi,ema,atr].filter(Boolean).join(' · '))+'</div>'+(zones?'<div class="small">'+escapeHtml(zones)+'</div>':'')+candidateHtml+'<div class="small">DXY: '+escapeHtml(f.dxy_status||'نامشخص')+' · رویدادهای HIGH: '+macro+'</div><div class="small">RESEARCH_ONLY · OBSERVE_ONLY · امتیازها احتمال برد نیستند · بدون ورود اجرایی</div></article>';
  }).join(''));
 }
 const signals=Array.isArray(payload?.active_signals)?payload.active_signals:[];
 const feedAvailable=payload?.signal_feed_available===true;
 const visible=signals.filter(x=>['BUY','SELL'].includes(String(x.direction||'').toUpperCase()));
 if(!signalHost)return;
 if(!feedAvailable){
  setAgentHTML(signalHost,'<div class="empty">فید سیگنال موتور اصلی در این چرخه در دسترس نبود؛ داده قدیمی به‌عنوان فرصت جاری نمایش داده نمی‌شود.</div>');
 }else if(!visible.length){
  setAgentHTML(signalHost,'<div class="empty">در آخرین چرخه سیگنال واجد شرایطی ثبت نشد؛ وضعیت WAIT است.</div>');
 }else{
  setAgentHTML(signalHost,visible.map(signal=>{
   const symbol=String(signal.symbol||'—'),targets=(Array.isArray(signal.take_profits)?signal.take_profits:[]).slice(0,3);
   const direction=String(signal.direction||'').toUpperCase()==='BUY'?'BUY':'SELL';
   const tier=String(signal.tier||'FORMING'),tierIndex=Number(signal.tier_index)||({STRONG:1,VALID:2,FORMING:3}[tier]||3);
   const stamp=workspaceAgentDateTime(signal.generated_at_ms||signal.signal_created_ms||signal.created_ms||payload?.generated_at_ms);
   const reasons=Array.isArray(signal.reason_codes)?signal.reason_codes.slice(0,3).join(' · '):'';
   const archiveKey='workspace-core:'+String(signal.signal_id||signal.id||[symbol,direction,signal.engine||signal.cycle,signal.entry,signal.stop_loss,targets.join(',')].join('|'));
   return '<article class="wa-signal-ticket '+direction.toLowerCase()+'" data-auto-archive="true" data-archive-kind="workspace-core" data-archive-key="'+escapeHtml(archiveKey)+'"><div class="wa-ticket-head"><strong>'+escapeHtml(symbol)+'</strong><span class="wa-ticket-direction '+direction.toLowerCase()+'">'+direction+'</span></div><div class="wa-ticket-time">🕒 '+escapeHtml(stamp)+' · '+escapeHtml(signal.horizon||signal.cycle||'—')+'</div><div class="wa-ticket-level entry"><small>📍 نقطه ورود</small><b>'+escapeHtml(workspaceAgentPrice(signal.entry,symbol))+'</b></div><div class="wa-ticket-levels">'+targets.map((v,i)=>'<div class="wa-ticket-level target"><small>🎯 هدف '+(i+1)+'</small><b>'+escapeHtml(workspaceAgentPrice(v,symbol))+'</b></div>').join('')+'<div class="wa-ticket-level stop"><small>🛑 حد ضرر</small><b>'+escapeHtml(workspaceAgentPrice(signal.stop_loss,symbol))+'</b></div></div><div class="wa-ticket-foot">رده '+tierIndex+' · '+escapeHtml(tier)+' · '+escapeHtml(signal.meta_state||'—')+' · '+escapeHtml(reasons)+' · بدون اجرای خودکار</div></article>';
  }).join(''));
 }
}
const AUTO_SIGNAL_ARCHIVE_KEY='elia_quant_auto_signal_archive_v1';
const AUTO_SIGNAL_ARCHIVE_DELAY_MS=300000;
function readAutoSignalArchive(){
 try{const parsed=JSON.parse(localStorage.getItem(AUTO_SIGNAL_ARCHIVE_KEY)||'[]');return Array.isArray(parsed)?parsed.filter(x=>x&&typeof x.key==='string'):[];}catch(_){return [];}
}
function writeAutoSignalArchive(items){
 try{localStorage.setItem(AUTO_SIGNAL_ARCHIVE_KEY,JSON.stringify(items.slice(-50)));}catch(_){}
}
function renderAutoArchivedSignals(){
 const host=$('autoArchivedSignalCards');if(!host)return;
 const items=readAutoSignalArchive().filter(x=>x.kind==='workspace-agent'&&x.archived_at_ms&&x.html);
 host.replaceChildren();
 if(!items.length){host.className='empty';host.textContent='هنوز کارتی به تاریخچه خودکار منتقل نشده است.';return;}
 host.className='auto-archive-list';
 for(const item of items.slice().reverse()){
  const template=document.createElement('template');template.innerHTML=String(item.html||'');
  template.content.querySelectorAll('script,iframe,object,embed').forEach(node=>node.remove());
  template.content.querySelectorAll('*').forEach(node=>Array.from(node.attributes||[]).forEach(attr=>{
   if(/^on/i.test(attr.name))node.removeAttribute(attr.name);
   if((attr.name==='href'||attr.name==='src')&&/^\s*javascript:/i.test(attr.value))node.removeAttribute(attr.name);
  }));
  const card=template.content.firstElementChild;
  if(!card)continue;
  if(!['ARTICLE','DIV'].includes(card.tagName))continue;
  card.removeAttribute('data-auto-archive');card.removeAttribute('data-archive-key');card.dataset.autoArchived='true';
  const wrapper=document.createElement('article');wrapper.className='auto-archive-item';wrapper.appendChild(card);
  const note=document.createElement('div');note.className='auto-archive-note';
  note.textContent='منتقل‌شده در '+new Date(Number(item.archived_at_ms)).toLocaleString('fa-IR')+' · نتیجه TP/SL در تاریخچه سرور و بخش بررسی نتایج نگهداری می‌شود.';
  wrapper.appendChild(note);host.appendChild(wrapper);
 }
}
function archiveLiveSignalCards(){
 const hostIds=['workspaceAgentCards'];
 const items=readAutoSignalArchive();let changed=false;const now=Date.now();
 for(const id of hostIds){
  const host=$(id);if(!host)continue;
  host.querySelectorAll('[data-auto-archive="true"]').forEach(card=>{
   const key=String(card.dataset.archiveKey||'').trim();if(!key)return;
   let item=items.find(x=>x.key===key);
   if(!item){let issued=Number(card.dataset.signalCreatedMs||0);if(issued>0&&issued<1e12)issued*=1000;if(!Number.isFinite(issued)||issued<=0)issued=now;item={key,kind:'workspace-agent',first_seen_ms:issued,archived_at_ms:0,html:''};items.push(item);changed=true;}
   if(item.archived_at_ms){card.hidden=true;return;}
   if(now-Number(item.first_seen_ms||now)>=AUTO_SIGNAL_ARCHIVE_DELAY_MS){
    item.archived_at_ms=now;item.html=card.outerHTML;item.kind=card.dataset.archiveKind||item.kind;card.hidden=true;changed=true;
   }
  });
 }
 if(changed)writeAutoSignalArchive(items);
 renderAutoArchivedSignals();
}
function renderSignalDiagnostics(analysis,updatedAtMs){
 const host=$('signalEngineDiagnostics');if(!host||!analysis)return;
 const symbols=analysis.symbols&&typeof analysis.symbols==='object'?analysis.symbols:{};
 const rows=Object.entries(symbols).flatMap(([symbol,item])=>(Array.isArray(item?.signals)?item.signals:[]).map(signal=>({...signal,symbol:signal.symbol||symbol})));
 const decisions=Array.isArray(analysis.meta_governance?.decisions)?analysis.meta_governance.decisions:[];
 const meta=analysis.meta_governance?.summary||{};
 const counts={},reasons={},engineLines=[];
 for(const item of decisions){const state=String(item.decision||item.state||'UNKNOWN').toUpperCase();counts[state]=(counts[state]||0)+1;for(const code of (Array.isArray(item.reason_codes)?item.reason_codes:[])){const key=String(code);reasons[key]=(reasons[key]||0)+1;}}
 for(const [symbol,item] of Object.entries(symbols)){
  for(const code of (Array.isArray(item?.blocked_reasons)?item.blocked_reasons:[])){const key=symbol+': '+String(code);reasons[key]=(reasons[key]||0)+1;}
  const engines=item?.engine_diagnostics&&typeof item.engine_diagnostics==='object'?item.engine_diagnostics:{};
  for(const [engine,result] of Object.entries(engines)){
   if(!result||typeof result!=='object')continue;
   const state=String(result.status||result.state||'—');
   const why=Array.isArray(result.reasons)?result.reasons:Array.isArray(result.reason_codes)?result.reason_codes:[];
   if(state!=='SIGNAL'||why.length)engineLines.push(symbol+' '+engine+': '+state+(why.length?' — '+why.slice(0,2).join('؛ '):''));
  }
 }
 const topReasons=Object.entries(reasons).sort((a,b)=>b[1]-a[1]).slice(0,6).map(([name,count])=>escapeHtml(name)+' ('+count+')').join(' · ');
 const stamp=updatedAtMs?new Date(Number(updatedAtMs)).toLocaleString('fa-IR'):'نامشخص';
 const age=updatedAtMs?Math.max(0,Math.round((Date.now()-Number(updatedAtMs))/60000))+' دقیقه قبل':'نامشخص';
 const stateLine=Object.entries(counts).map(([name,count])=>escapeHtml(name)+': '+count).join(' · ')||'هنوز تصمیم ممیزی‌شده‌ای گزارش نشده است';
 const pairLine=['EURUSD','GBPUSD','USDJPY'].map(symbol=>{const item=symbols[symbol]||{};return symbol+': '+(Array.isArray(item.signals)?item.signals.length:0)+' سیگنال · '+String(item.market_status||item.status||'WAIT');}).join(' · ');
 const metaLine='ورودی Meta: '+(meta.received??'—')+' · پذیرفته: '+(meta.accepted??'—')+' · فعال: '+(meta.active??'—')+' · واچ‌لیست: '+(meta.watchlist??'—')+' · بازبینی: '+(meta.review??'—')+' · رد: '+(meta.vetoed??'—');
 const engineLine=engineLines.slice(0,8).map(x=>escapeHtml(x)).join(' | ');
 const rawValue=Number(analysis.summary?.signals??rows.length);const rawCount=Number.isFinite(rawValue)?rawValue:rows.length;
 host.innerHTML='<b>ممیزی تولید سیگنال · بدون ساخت سیگنال مصنوعی</b><div class="small">آخرین تحلیل: '+escapeHtml(stamp)+' · '+escapeHtml(age)+'</div><div class="small">'+escapeHtml(pairLine)+' · سیگنال‌های خروجی تحلیل: '+rawCount+'</div><div class="small">'+escapeHtml(metaLine)+'</div><div class="small">تصمیم‌های Meta-Controller: '+stateLine+'</div><div class="small">علت‌های WAIT / رد / محدودیت: '+(topReasons||'در پاسخ فعلی علت مشخصی ثبت نشده است')+'</div><div class="small">وضعیت موتورهای مستقل: '+(engineLine||'جزئیات تشخیصی موتور در پاسخ فعلی موجود نیست')+'</div>'+(rawCount?'':'<div class="small wait">در آخرین تحلیل هیچ سیگنال قابل‌نمایشی باقی نمانده است. شمار ورودی Meta و علت‌های موتورهای مستقل بالا مشخص می‌کند مشکل از نبود نامزد است یا از رد/بازبینی؛ هیچ شرطی دور زده نمی‌شود.</div>');
}
function workspaceAgentDateTime(value){
 let n=Number(value||0);if(!Number.isFinite(n)||n<=0)return 'زمان ثبت نشده';if(n<1e12)n*=1000;
 try{return new Date(n).toLocaleString('fa-IR',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});}catch(_){return new Date(n).toLocaleString('fa-IR');}
}
function renderWorkspaceAgentHistory(history){
 const hosts=[$('workspaceAgentHistory'),$('workspaceAgentHistoryPage')].filter(Boolean);
 if(!hosts.length)return;
 const signals=Array.isArray(history?.signals)?history.signals:(Array.isArray(history?.items)?history.items.map(item=>({symbol:item.symbol,direction:item.direction,horizon:item.horizon||item.card_type,first_seen_ms:item.generated_at_ms,last_seen_ms:item.updated_at_ms,data:{...item,review:item.review||{}}})):[]);
 const alerts=Array.isArray(history?.protection_alerts)?history.protection_alerts:[];
 const outcomeLabels={OPEN:'هنوز هیچ سطحی لمس نشده',TP1_REACHED:'هدف اول لمس شد؛ موقعیت باز است',TP2_REACHED:'هدف دوم لمس شد؛ موقعیت باز است',TP3_REACHED:'هدف سوم لمس شد',STOP_LOSS:'حد ضرر لمس شد',STOP_AFTER_TP1:'حد ضرر پس از هدف اول لمس شد',STOP_AFTER_TP2:'حد ضرر پس از هدف دوم لمس شد',STOP_AFTER_TP3:'حد ضرر پس از هدف سوم لمس شد',AMBIGUOUS_SAME_CANDLE:'مبهم: هدف و حد ضرر در یک کندل لمس شدند؛ ترتیب نامشخص است',LEFT_CENSORED_INSUFFICIENT_HISTORY:'تاریخچه کافی از زمان ایجاد موجود نیست',UNVERIFIED_MISSING_OR_INVALID_SIGNAL_TIMESTAMP:'زمان ایجاد سیگنال تأیید نشده',CORE_NO_LONGER_ACTIVE_NO_TP_SL_CONFIRMATION:'دیگر فعال نیست؛ نتیجه TP/SL تأیید نشده',WAITING_FOR_CLOSED_BAR:'در انتظار کندل بسته بعدی',WAITING_FOR_SOURCE_TIMESTAMP:'در انتظار زمان منبع',INSUFFICIENT_VALIDATED_CANDLES:'کندل معتبر کافی نیست',STALE_CANDLES_NO_REVIEW:'کندل‌ها قدیمی‌اند؛ بررسی متوقف است',PENDING_REVIEW:'هنوز نتیجه با داده معتبر تأیید نشده است',EXPIRED:'مهلت اعتبار سیگنال پایان یافت؛ لمس‌های قبلی حفظ شده‌اند'};
 const signalHtml=signals.map(item=>{
  const d=item.data&&typeof item.data==='object'?item.data:{},symbol=String(item.symbol||'—'),direction=String(item.direction||'').toUpperCase()==='BUY'?'BUY':'SELL';
  const targets=(Array.isArray(d.take_profits)?d.take_profits:[]).slice(0,3),review=d.review&&typeof d.review==='object'?d.review:{};
  const status=String(review.status||'PENDING_REVIEW'),label=outcomeLabels[status]||status;
  const outcomeClass=status==='AMBIGUOUS_SAME_CANDLE'?'ambiguous':status.startsWith('STOP')?'stop':status.startsWith('TP')?'target':'pending';
  const highestRaw=Number(review.highest_target_reached||0),reportedHighest=Number.isFinite(highestRaw)?Math.max(0,Math.min(3,Math.floor(highestRaw))):0;
  const statusTarget=Number((status.match(/^TP([1-3])_/)||[])[1]||0);
  const stopAfterTarget=Number((status.match(/^STOP_AFTER_TP([1-3])$/)||[])[1]||0);
  const sameBarTargets=Array.isArray(review.targets_touched)?review.targets_touched.map(Number).filter(x=>Number.isInteger(x)&&x>=1&&x<=3):[];
  const highest=Math.max(reportedHighest,statusTarget,stopAfterTarget,...sameBarTargets);
  const reviewPending=['PENDING_REVIEW','WAITING_FOR_CLOSED_BAR','WAITING_FOR_SOURCE_TIMESTAMP','INSUFFICIENT_VALIDATED_CANDLES','STALE_CANDLES_NO_REVIEW','LEFT_CENSORED_INSUFFICIENT_HISTORY','UNVERIFIED_MISSING_OR_INVALID_SIGNAL_TIMESTAMP','CORE_NO_LONGER_ACTIVE_NO_TP_SL_CONFIRMATION'].includes(status);
  const stopTouched=review.stop_loss_touched===true||status==='STOP_LOSS'||status.startsWith('STOP_AFTER_TP')||status==='AMBIGUOUS_SAME_CANDLE';
  const stopNotTouched=review.stop_loss_touched===false||(['OPEN','TP1_REACHED','TP2_REACHED','TP3_REACHED'].includes(status)&&!stopTouched);
  const stopLabel=stopTouched?'بله — لمس شده':stopNotTouched?'خیر — لمس نشده':'هنوز قابل تأیید نیست';
  const highestLabel=highest?'TP'+highest:(reviewPending?'هنوز قابل تأیید نیست':status==='AMBIGUOUS_SAME_CANDLE'?'هدف لمس شده؛ شماره هدف نامشخص است':'هیچ‌کدام');
  const sequence=Array.isArray(review.event_sequence)?review.event_sequence.map(event=>{const name=String(event?.event||event?.type||'');const stamp=event?.timestamp_ms||event?.ts_ms||event?.time_ms;return (name?name.replace(/_/g,' '):'رویداد')+(stamp?' · '+workspaceAgentDateTime(stamp):'');}).filter(Boolean).join(' ← '):'';
  const levels=targets.map((v,i)=>'<div class="wa-ticket-level target"><small>🎯 هدف '+(i+1)+'</small><b>'+escapeHtml(workspaceAgentPrice(v,symbol))+'</b></div>').join('');
  const created=d.generated_at_ms||d.signal_created_ms||d.created_ms||item.first_seen_ms;
  return '<article class="wa-history-card '+direction.toLowerCase()+'"><div class="wa-ticket-head"><strong>'+escapeHtml(symbol)+' · '+escapeHtml(item.horizon||'—')+'</strong><span class="wa-ticket-direction '+direction.toLowerCase()+'">'+direction+'</span></div><div class="wa-ticket-time">🕒 ایجاد: '+escapeHtml(workspaceAgentDateTime(created))+' · آخرین بررسی: '+escapeHtml(workspaceAgentDateTime(review.updated_at_ms||item.last_seen_ms))+'</div><div class="wa-ticket-level entry"><small>📍 نقطه ورود</small><b>'+escapeHtml(workspaceAgentPrice(d.entry,symbol))+'</b></div><div class="wa-ticket-levels">'+levels+'<div class="wa-ticket-level stop"><small>🛑 حد ضرر</small><b>'+escapeHtml(workspaceAgentPrice(d.stop_loss,symbol))+'</b></div></div><div class="wa-outcome '+outcomeClass+'">نتیجه نهایی بررسی: '+escapeHtml(label)+'</div><div class="wa-ticket-foot"><b>🛑 حد ضرر لمس شده؟</b> '+escapeHtml(stopLabel)+'<br><b>🎯 بالاترین هدف لمس‌شده:</b> '+escapeHtml(highestLabel)+(sequence?'<br><b>ترتیب رویدادها:</b> '+escapeHtml(sequence):'')+'</div><div class="wa-ticket-foot">رده '+escapeHtml(d.tier||'FORMING')+' · امتیاز فنی '+escapeHtml(d.score??'—')+' (احتمال برد نیست) · '+escapeHtml(review.note||'')+' · '+escapeHtml(review.method==='LIVE_BID_ASK_QUOTE'?'قیمت لحظه‌ای Bid/Ask':(review.method||'CLOSED_OHLC_PROXY'))+' · نتیجه اجرای واقعی بروکر نیست</div></article>';
 }).join('');
 const alertHtml=alerts.map(item=>'<article class="wa-history-card"><div class="wa-ticket-head"><strong>'+escapeHtml(item.symbol||'—')+' · هشدار '+escapeHtml(item.action||'—')+'</strong><span class="wa-ticket-direction sell">'+escapeHtml(item.severity||'—')+'</span></div><div class="wa-ticket-time">🕒 '+escapeHtml(workspaceAgentDateTime(item.last_seen_ms))+'</div><div class="wa-ticket-foot">'+escapeHtml(item.data?.recommendation||'هشدار پژوهشی؛ بدون اجرای خودکار')+'</div></article>').join('');
 const markup=(signalHtml||'<div class="empty">هنوز سیگنالی در تاریخچه Workspace Agent ثبت نشده است.</div>')+(alertHtml||'');
 hosts.forEach(host=>setAgentHTML(host,markup));
}
function renderWorkspaceAgentPerformance(data){
 const host=$('workspaceAgentPerformance');if(!host)return;
 if(!data||typeof data!=='object'){setAgentHTML(host,'<div class="empty">گزارش عملکرد Workspace در دسترس نیست.</div>');return;}
 const total=Number(data.total||0),wins=Number(data.wins||0),losses=Number(data.losses||0),pending=Number(data.pending||0);
 const pct=data.win_rate_pct==null?'—':(Number.isFinite(Number(data.win_rate_pct))?Number(data.win_rate_pct).toFixed(2)+'%':'—');
 const metric=(label,value)=>'<div class="wa-performance-metric"><small>'+label+'</small><strong>'+escapeHtml(String(value))+'</strong></div>';
 setAgentHTML(host,'<div class="wa-performance-grid">'+metric('کل رکوردهای واجد شرایط',total)+metric('نرخ برد تأییدشده',pct)+metric('اهداف کامل',wins)+metric('حدضرر کامل',losses)+metric('در انتظار نتیجه',pending)+metric('خارج از آمار پژوهشی',Number(data.research_excluded||0))+'</div><div class="history-meta">'+escapeHtml(data.profit_loss_note||'لمس سطح با کندل، اجرای واقعی بروکر را اثبات نمی‌کند.')+'</div>');
}
async function loadWorkspaceAgent(force=false){
 if(workspaceAgentBusy||document.hidden)return;
 if(!force&&Date.now()-workspaceAgentLoadedAt<15000)return;
 workspaceAgentBusy=true;
 try{
  const [payload,history,signalHistory,performance]=await Promise.all([
   api('/api/quant/research-agent/cards'),
   api('/api/quant/research-agent/history?limit=100'),
   api('/api/quant/research-agent/signal-history?limit=100'),
   api('/api/quant/research-agent/performance')
  ]);
  renderWorkspaceAgent(payload);
  renderWorkspaceAgentHistory({signals:undefined,protection_alerts:[],items:Array.isArray(signalHistory?.items)?signalHistory.items:[]});
  renderWorkspaceAgentPerformance(performance);
  workspaceAgentLoadedAt=Date.now();
 }catch(e){
  setAgentText('workspaceAgentStatus','دریافت اطلاعات Agent ناموفق بود: '+(e?.message||String(e)));
  setAgentHTML('workspaceAgentCards','<div class="empty">اتصال Worker یا API هنوز کامل نشده است.</div>');
 }finally{workspaceAgentBusy=false}
}
$('workspaceAgentRefresh')?.addEventListener('click',()=>loadWorkspaceAgent(true));
 $('workspaceHistoryRefresh')?.addEventListener('click',()=>loadWorkspaceAgent(true));

function renderAnalysis(r){for(const [sym,prefix] of [['EURUSD','eur'],['GBPUSD','gbp'],['USDJPY','jpy']]){const item=((r.symbols||{})[sym]||{});const signals=item.signals||[];const decisions=((r.meta_governance||{}).decisions||[]).filter(d=>d.symbol===sym);const vetoes=decisions.filter(d=>d.decision==='VETOED');$(prefix+'State').textContent=signals.length?signals.map(s=>s.direction+' · '+(s.cycle||s.engine||'SETUP')).join(' | '):'WAIT · سیگنال تأییدشده‌ای وجود ندارد';const metaNote=vetoes.length?' · وتو: '+vetoes.length+' ('+vetoes.map(v=>(v.reason_codes||[]).join('/')).join('، ')+')':'';const motorSummary=sym==='USDJPY'?' · موتورها: '+Object.entries((item.usd_jpy_engines||{}).motors||{}).map(([id,m])=>id.replace('USDJPY-','')+': '+(m.available?'فعال':'داده ناکافی')).join(' | '):'';$(prefix+'Detail').textContent=((item.blocked_reasons||[]).join(' | ')||'وضعیت: '+(item.market_status||item.status||'نامشخص')+' · تعداد سیگنال: '+signals.length)+metaNote+motorSummary;}renderSignalPage(r,lastAnalysisAtMs);}

function formatSignalDateTime(value){
 const ms=Number(value);
 if(!Number.isFinite(ms)||ms<=0)return 'زمان ثبت نشده';
 try{return new Date(ms).toLocaleString('fa-IR',{dateStyle:'medium',timeStyle:'medium'});}catch(_){return new Date(ms).toLocaleString('fa-IR');}
}
function motorCode(x){const explicit=String(x?.motor_id||"").toUpperCase();if(explicit)return explicit.replace(/[^A-Z0-9_-]/g,"").slice(0,24);return String(x?.source||"").toUpperCase()==="QUANT_FX_MOE"?"Q-MOE":"CORE-"+String(x?.cycle||x?.engine||"SCALP").toUpperCase();}
function motorBadge(x){return '<span class="motor-badge" title="شناسه مستقل موتور برای بررسی زنده">موتور '+escapeHtml(motorCode(x))+'</span>';}
function observerBadges(x){const rows=Array.isArray(x?.motor_observers)?x.motor_observers:[];return rows.length?'<div class="motor-observers">همراه: '+rows.map(o=>'<span class="motor-observer" title="'+escapeHtml(o.role||"")+'">'+escapeHtml(o.motor_id)+' · '+escapeHtml(o.status||"RESEARCH_ONLY")+'</span>').join(" ")+'</div>':"";}
function renderSignalPage(r,generatedAtMs){
 const out=[];
 for(const [sym,item] of Object.entries(r.symbols||{})){
  const signals=item.signals||[];
  if(!signals.length){
   out.push('<article class="signal-card"><div class="signal-head"><strong>'+escapeHtml(sym)+' · WAIT</strong><b class="wait">در انتظار</b></div><div class="small">'+escapeHtml((item.blocked_reasons||[]).join('؛ ')||item.market_status||'هنوز الگوی معتبر تأیید نشده است')+'</div></article>');
   continue;
  }
  const independence=item.signal_independence||{}; const thesisSummary=r.meta_governance?.theses||[];
  const independenceNote='<div class="small">تعداد خروجی: '+Number(independence.rendered_signal_count||signals.length)+' · تزهای مستقل کل: '+Number(r.meta_governance?.summary?.independent_thesis_count??independence.independent_thesis_count??signals.length)+(independence.self_hedge_within_spread?' · هشدار: هم‌پوشانی BUY/SELL داخل اسپرد':'')+'</div>';
  for(const x of signals){
   const tps=(x.take_profits||[]).map((v,i)=>'TP'+(i+1)+': '+fmtPrice(x.symbol,v)).join(' · ');
   const issuedAt=x.created_ms||x.created_at_ms||x.timestamp_ms||x.ts||generatedAtMs;
   const governance=x.governance||{},warnings=governance.warnings||[],meta=x.meta_decision||{};
   const stateClass=meta.state==='REJECTED'?'badText':(meta.state==='REVIEW'||meta.state==='WATCHLIST'?'wait':'goodText'); const stateLabel=meta.state==='WATCHLIST'?'واچ‌لیست · بدون ورود':meta.state==='REJECTED'?'رد خودکار':meta.state==='ACTIVE'?'فعال':meta.state||'UNKNOWN'; const thesis=x.thesis||{},risk=x.risk_governance||{}; const metaBadge='<div class="small"><b class="'+stateClass+'">متا: '+escapeHtml(stateLabel)+'</b>'+(meta.reason_codes?.length?' · '+escapeHtml(meta.reason_codes.join(' · ')):'')+'</div>'; const scoreBadge=x.score_display?.display?'<div class="small">امتیاز: '+escapeHtml(x.score_display.display)+'</div>':''; const thesisBadge='<div class="small">تز: '+escapeHtml(thesis.id||'نامشخص')+' · بودجه ریسک تز: ۱ واحد · ضریب ریسک: '+Number(risk.risk_budget_multiplier??1).toFixed(2)+'</div>';
   const governanceBadge='<div class="small">'+(warnings.length?'<b class="wait">بازبینی ریسک: '+escapeHtml(warnings.join(' · '))+'</b>':'حاکمیت ریسک: بدون هشدار ثبت‌شده')+' · سشن '+escapeHtml(governance.session?.name||'—')+' ('+Number(governance.session?.weight??0).toFixed(2)+') · همگرایی MTF '+escapeHtml(governance.mtf_confluence?.state||'—')+'</div>';
   const archiveKey='core:'+String(x.signal_id||x.id||[sym,x.direction,x.engine||x.cycle,x.source_candle_ts||x.signal_created_ms||x.timestamp_ms||x.ts||x.entry,x.stop_loss,(x.take_profits||[]).join(',')].join('|'));
   out.push('<article class="signal-card" data-auto-archive="true" data-archive-kind="core" data-archive-key="'+escapeHtml(archiveKey)+'"><div class="signal-head"><strong>'+escapeHtml(sym)+' · '+escapeHtml(x.direction)+' · '+escapeHtml(x.engine||x.cycle||'')+'</strong><b class="'+(meta.state==='WATCHLIST'?'wait':meta.state==='REVIEW'?'wait':'goodText')+'">'+(meta.state==='WATCHLIST'?'در انتظار تأیید':meta.state==='REVIEW'?'نیازمند بازبینی':'فعال · پژوهشی')+'</b></div>'+metaBadge+scoreBadge+thesisBadge+independenceNote+governanceBadge+'<div class="signal-issued">تاریخ و ساعت ارائه: '+escapeHtml(formatSignalDateTime(issuedAt))+'</div><div class="motor-line">'+motorBadge(x)+'<span class="small">'+escapeHtml(x.source||'BASE_ENGINE')+'</span></div>'+observerBadges(x)+'<div class="signal-grid"><span>ورود: '+fmtPrice(x.symbol,x.entry)+'</span><span>حد ضرر: '+(x.stop_loss==null?'—':fmtPrice(x.symbol,x.stop_loss))+'</span><span>'+escapeHtml(tps||'هدف ثبت نشده')+'</span><span>اعتبار: '+escapeHtml(x.expires_minutes||'—')+' دقیقه</span></div><div class="small">'+escapeHtml((x.rationale||[]).join('؛ ')||x.confidence_label||'')+'</div></article>');
  }
 }
 $('signalsPageOutput').innerHTML=out.join('')||'<div class="empty">فعلاً سیگنال فعالی وجود ندارد.</div>';
}
function emaSeries(values,period){const out=[];const k=2/(period+1);let v=null;for(const x of values){v=v===null?x:x*k+v*(1-k);out.push(v);}return out;}
function smaSeries(values,period){return values.map((_,i)=>i+1<period?null:values.slice(i+1-period,i+1).reduce((a,b)=>a+b,0)/period);}
function rsiSeries(values,period=14){const out=Array(values.length).fill(null);if(values.length<=period)return out;let gain=0,loss=0;for(let i=1;i<=period;i++){const d=values[i]-values[i-1];gain+=Math.max(0,d);loss+=Math.max(0,-d);}let ag=gain/period,al=loss/period;out[period]=al===0?100:100-100/(1+ag/al);for(let i=period+1;i<values.length;i++){const d=values[i]-values[i-1];ag=(ag*(period-1)+Math.max(0,d))/period;al=(al*(period-1)+Math.max(0,-d))/period;out[i]=al===0?100:100-100/(1+ag/al);}return out;}
function renderProCandleChart(targetId,metaId,rawBars,symbol,tf,windowSize,bannerId){
 const target=$(targetId),meta=$(metaId);if(!target||!meta)return;
 const bars=(rawBars||[]).filter(b=>[b.open,b.high,b.low,b.close].every(v=>Number.isFinite(Number(v)))&&Number(b.low)>0).slice(-windowSize);
 const closedInfo=marketClosedInfo(bars.length?marketBarTime(bars[bars.length-1]):0,tf);renderClosedBanner(bannerId,closedInfo,bars.length);
 if(bars.length<20){target.textContent='برای '+symbol+' در '+tf+' حداقل ۲۰ کندل معتبر لازم است؛ داده موجود: '+bars.length;meta.textContent='تاریخچه کافی نیست؛ داده مصنوعی تولید نمی‌شود.';return;}
 const closes=bars.map(b=>Number(b.close)),highs=bars.map(b=>Number(b.high)),lows=bars.map(b=>Number(b.low));
 const ma20=smaSeries(closes,20),ma50=smaSeries(closes,50),rsi=rsiSeries(closes,14),fast=emaSeries(closes,12),slow=emaSeries(closes,26),macd=fast.map((v,i)=>v-slow[i]),signal=emaSeries(macd,9),hist=macd.map((v,i)=>v-signal[i]);
 const W=1040,H=570,L=18,R=82,plotW=W-L-R,priceTop=28,priceBottom=330,rsiTop=365,rsiBottom=438,macdTop=465,macdBottom=535;
 const min=Math.min(...lows),max=Math.max(...highs),pad=Math.max((max-min)*.07,symbol==='DXY'?.015:.00012),lo=min-pad,hi=max+pad,span=hi-lo||1;
 const x=i=>L+(i+.5)*plotW/bars.length, y=v=>priceBottom-(v-lo)/span*(priceBottom-priceTop),step=plotW/bars.length,cw=Math.max(2,Math.min(11,step*.62));
 const fmt=v=>Number(v).toFixed(symbol==='DXY'?3:5),date=v=>{const ms=marketBarTime(v);const d=new Date(ms);return ms&&Number.isFinite(d.getTime())?d.toLocaleString('fa-IR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):String(v.ts??v.timestamp??v.time??'—');};
 let svg='<svg class="pro-market-svg" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="نمودار حرفه‌ای '+symbol+' '+tf+'">';
 for(let k=0;k<=5;k++){const yy=priceTop+(priceBottom-priceTop)*k/5,p=hi-(hi-lo)*k/5;svg+='<line class="chart-grid" x1="'+L+'" y1="'+yy+'" x2="'+(W-R)+'" y2="'+yy+'"/><text class="chart-axis" x="'+(W-R+8)+'" y="'+(yy+4)+'">'+fmt(p)+'</text>';}
 for(let k=0;k<=4;k++){const xx=L+plotW*k/4;svg+='<line class="chart-grid chart-grid-vertical" x1="'+xx+'" y1="'+priceTop+'" x2="'+xx+'" y2="'+macdBottom+'"/>';}
 const poly=(arr,mapper,klass)=>{let d='';arr.forEach((v,i)=>{if(v===null||!Number.isFinite(v))return;d+=(d?' L':'M')+x(i).toFixed(2)+' '+mapper(v).toFixed(2);});return d?'<path class="'+klass+'" d="'+d+'"/>':'';};
 bars.forEach((b,i)=>{const o=Number(b.open),c=Number(b.close),h=Number(b.high),l=Number(b.low),up=c>=o,xx=x(i),top=Math.min(y(o),y(c)),body=Math.max(1.4,Math.abs(y(o)-y(c)));const title=date(b)+' | O '+fmt(o)+' H '+fmt(h)+' L '+fmt(l)+' C '+fmt(c);svg+='<g><title>'+escapeHtml(title)+'</title><line class="'+(up?'candle-up':'candle-down')+'" x1="'+xx+'" y1="'+y(h)+'" x2="'+xx+'" y2="'+y(l)+'"/><rect class="'+(up?'candle-up-fill':'candle-down-fill')+'" x="'+(xx-cw/2)+'" y="'+top+'" width="'+cw+'" height="'+body+'" rx="1"/></g>';});
 svg+=poly(ma20,y,'chart-ma20')+poly(ma50,y,'chart-ma50');
 const last=closes[closes.length-1],lastY=y(last);svg+='<line class="chart-current" x1="'+L+'" y1="'+lastY+'" x2="'+(W-R)+'" y2="'+lastY+'"/><rect class="chart-price-tag" x="'+(W-R+2)+'" y="'+(lastY-10)+'" width="'+(R-4)+'" height="20" rx="3"/><text class="chart-price-tag-text" x="'+(W-R+6)+'" y="'+(lastY+4)+'">'+fmt(last)+'</text>';
 svg+='<text class="chart-panel-title" x="'+L+'" y="17">PRICE · SMA 20 / SMA 50</text>';
 if(closedInfo.closed)svg+='<text class="chart-closed-mark" x="'+(L+230)+'" y="17">'+(closedInfo.reason==='weekend'||closedInfo.reason==='holiday'?'MARKET CLOSED':'NO LIVE DATA')+' · LAST AVAILABLE</text>';
 const timeIdx=[0,Math.floor((bars.length-1)*.25),Math.floor((bars.length-1)*.5),Math.floor((bars.length-1)*.75),bars.length-1];timeIdx.forEach(i=>{svg+='<text class="chart-axis" x="'+x(i)+'" y="350" text-anchor="middle">'+escapeHtml(date(bars[i]))+'</text>';});
 svg+='<line class="chart-panel-line" x1="'+L+'" y1="'+rsiTop+'" x2="'+(W-R)+'" y2="'+rsiTop+'"/><text class="chart-panel-title" x="'+L+'" y="'+(rsiTop-8)+'">RSI 14</text>';
 [30,50,70].forEach(v=>{const yy=rsiBottom-(v/100)*(rsiBottom-rsiTop);svg+='<line class="chart-grid" x1="'+L+'" y1="'+yy+'" x2="'+(W-R)+'" y2="'+yy+'"/><text class="chart-axis" x="'+(W-R+8)+'" y="'+(yy+4)+'">'+v+'</text>';});
 svg+=poly(rsi,v=>rsiBottom-v/100*(rsiBottom-rsiTop),'chart-rsi');
 svg+='<line class="chart-panel-line" x1="'+L+'" y1="'+macdTop+'" x2="'+(W-R)+'" y2="'+macdTop+'"/><text class="chart-panel-title" x="'+L+'" y="'+(macdTop-8)+'">MACD 12 / 26 / 9</text>';
 const mvals=macd.concat(signal,hist).filter(Number.isFinite),mmax=Math.max(...mvals.map(Math.abs),1e-8),my=v=>(macdBottom+macdTop)/2-v/mmax*(macdBottom-macdTop)*.44,zero=my(0);
 svg+='<line class="chart-grid" x1="'+L+'" y1="'+zero+'" x2="'+(W-R)+'" y2="'+zero+'"/>';
 hist.forEach((v,i)=>{const yy=my(v),up=v>=0;svg+='<rect class="'+(up?'macd-positive':'macd-negative')+'" x="'+(x(i)-Math.max(1,cw/2))+'" y="'+Math.min(yy,zero)+'" width="'+Math.max(1,cw)+'" height="'+Math.max(1,Math.abs(zero-yy))+'"/>';});
 svg+=poly(macd,my,'chart-macd')+poly(signal,my,'chart-signal')+'</svg>';
 target.className='pro-chart-scroll';target.innerHTML=svg;
 const lastRsi=rsi[rsi.length-1],lastMacd=macd[macd.length-1],lastSignal=signal[signal.length-1];
 meta.textContent=symbol+' · '+tf+' · '+bars.length+' کندل واقعی · '+(closedInfo.closed?'آخرین قیمت موجود (نه زنده) ':'آخرین قیمت ')+fmt(last)+' · RSI(14) '+(lastRsi===null?'—':lastRsi.toFixed(1))+' · MACD '+lastMacd.toFixed(symbol==='DXY'?4:6)+' · '+date(bars[bars.length-1]);
}
function eventTimeMs(event){
 let value=Number(event.event_at_ms??event.timestamp_ms??event.time_ms);
 if(Number.isFinite(value)&&value>0)return value<1e11?value*1000:value;
 const raw=event.event_at||event.time||event.date_utc||event.date;
 const parsed=raw?Date.parse(String(raw)):NaN;
 return Number.isFinite(parsed)?parsed:0;
}
function eventDisplayMs(event){
 const exact=eventTimeMs(event);
 const mode=String(event.time_mode||event.time_precision||'exact').toLowerCase();
 if(exact&&mode==='exact'&&event.all_day!==true)return exact;
 const day=String(event.date_utc||'');
 const noon=day?Date.parse(day+'T12:00:00Z'):NaN;
 return Number.isFinite(noon)?noon:(exact||0);
}
function newsImpact(event){
 const raw=String(event.impact||event.importance||'').toLowerCase();
 if(raw==='high'||raw==='3'||raw==='۳'||raw.includes('high')||raw.includes('زیاد'))return 'high';
 if(raw==='medium'||raw==='2'||raw==='۲'||raw.includes('medium')||raw.includes('متوسط'))return 'medium';
 if(raw==='low'||raw==='1'||raw==='۱'||raw.includes('low')||raw.includes('کم'))return 'low';
 return 'unknown';
}
function scheduleQuantNewsAlerts(events){
 const bridge=window.FXAndroidBridge;
 if(!bridge||typeof bridge.scheduleNotification!=='function')return;
 try{if(!bridge.hasNotificationPermission()){bridge.requestNotificationPermission();return;}}catch(_){return;}
 let saved={};try{saved=JSON.parse(localStorage.getItem('elia_quant_news_alert_keys')||'{}')||{};}catch(_){}
 const now=Date.now(),windows=[480,60,30,5,2],desired={};
 for(const event of events){
  if(newsImpact(event)!=='high')continue;
  const currency=String(event.currency||event.country||'').toUpperCase();
  if(!['USD','EUR','GBP','JPY'].includes(currency))continue;
  if(event.all_day===true||String(event.time_mode||event.time_precision||'').toLowerCase()==='date')continue;
  const at=eventTimeMs(event);if(!at)continue;
  const name=String(event.name||event.title||'خبر مهم').slice(0,100);
  const identity=String(event.id||event.event_id||currency+':'+name+':'+at);
  for(const minutes of windows){
   const fireAt=at-minutes*60_000,key='quant-news:'+identity+':'+minutes;
   if(fireAt<=now+1000)continue;
   desired[key]=fireAt;
   if(Number(saved[key])===fireAt)continue;
   if(saved[key]){try{bridge.cancelScheduledNotification(key);}catch(_){}}
   try{
    const accepted=bridge.scheduleNotification(fireAt,'ELIA QUANT · هشدار خبر مهم',
      currency+' · '+name+' · '+minutes+' دقیقه تا انتشار',key);
    if(accepted)saved[key]=fireAt;
   }catch(_){}
  }
 }
 for(const key of Object.keys(saved)){
  if(!(key in desired)){try{bridge.cancelScheduledNotification(key);}catch(_){}delete saved[key];}
 }
 const keys=Object.keys(saved);
 if(keys.length>500){keys.sort((a,b)=>Number(saved[a])-Number(saved[b]));for(const key of keys.slice(0,keys.length-500)){try{bridge.cancelScheduledNotification(key);}catch(_){}delete saved[key];}}
 try{localStorage.setItem('elia_quant_news_alert_keys',JSON.stringify(saved));}catch(_){}
}

function impactBarTimeMs(bar){
 const raw=bar&&(bar.time_ms??bar.timestamp_ms??bar.ts??bar.time??bar.timestamp??bar.date);
 if(raw==null)return 0;
 if(typeof raw==='number'&&Number.isFinite(raw))return raw<1e11?raw*1000:raw;
 const parsed=Date.parse(String(raw));return Number.isFinite(parsed)?parsed:0;
}
function currencyImpactFromBars(data,event,currency){
 const bars=(data&&data.bars)||{},eventAt=eventTimeMs(event);
 if(!eventAt)return null;
 const pairMove=(symbol,invert=false)=>{
  const rows=((bars[symbol]||{}).M5||[]).filter(b=>Number.isFinite(Number(b.close))&&impactBarTimeMs(b)>0).sort((a,b)=>impactBarTimeMs(a)-impactBarTimeMs(b));
  const before=rows.filter(b=>impactBarTimeMs(b)<=eventAt).slice(-1)[0];
  const after=rows.filter(b=>impactBarTimeMs(b)>=eventAt+8*60_000).slice(-1)[0]||rows.filter(b=>impactBarTimeMs(b)>eventAt).slice(-1)[0];
  if(!before||!after||impactBarTimeMs(after)-eventAt<5*60_000)return null;
  const start=Number(before.close),end=Number(after.close);if(!(start>0&&end>0))return null;
  let pct=(end-start)/start*100;if(invert)pct=-pct;
  return {pct,from:impactBarTimeMs(before),to:impactBarTimeMs(after)};
 };
 if(currency==='EUR')return pairMove('EURUSD');
 if(currency==='GBP')return pairMove('GBPUSD');
 if(currency==='JPY')return pairMove('USDJPY',true);
 if(currency==='USD'){
  const eur=pairMove('EURUSD',true),gbp=pairMove('GBPUSD',true);
  if(!eur||!gbp||Math.sign(eur.pct)!==Math.sign(gbp.pct))return null;
  return {pct:(eur.pct+gbp.pct)/2,from:Math.min(eur.from,gbp.from),to:Math.min(eur.to,gbp.to)};
 }
 return null;
}
function renderGlobalCurrencyImpact(data){
 const target=$('globalNewsImpactBanner');if(!target)return;
 const now=Date.now(),storeKey='elia_quant_currency_impact_v1';
 let state={};try{state=JSON.parse(localStorage.getItem(storeKey)||'{}')||{};}catch(_){}
 const events=((((data||{}).news||{}).events)||[]).filter(e=>['USD','EUR','GBP'].includes(String(e.currency||e.country||'').toUpperCase())).filter(e=>newsImpact(e)==='high');
 for(const event of events){
  const currency=String(event.currency||event.country||'').toUpperCase(),at=eventTimeMs(event);
  if(!at||now<at||now-at>30*60_000)continue;
  const identity=String(event.id||event.event_id||currency+':'+String(event.name||event.title||'event')+':'+at);
  if(state[identity])continue;
  const move=currencyImpactFromBars(data,event,currency);if(!move)continue;
  const threshold=0.012;
  if(Math.abs(move.pct)<threshold)continue;
  const direction=move.pct>0?'strengthening':'weakening';
  state[identity]={currency,direction,detected_at_ms:now,expires_at_ms:now+30*60_000,event_at_ms:at};
 }
 for(const [key,item] of Object.entries(state))if(!item||Number(item.expires_at_ms)<=now)delete state[key];
 try{localStorage.setItem(storeKey,JSON.stringify(state));}catch(_){}
 const active=Object.values(state).sort((a,b)=>Number(b.detected_at_ms)-Number(a.detected_at_ms));
 if(!active.length){target.hidden=true;target.innerHTML='';return;}
 target.hidden=false;
 target.innerHTML=active.map(item=>{
  const color=item.direction==='strengthening'?'up':'down';
  const label=item.direction==='strengthening'?'اثر تقویتی':'اثر تضعیفی';
  const remaining=Math.max(0,Math.ceil((Number(item.expires_at_ms)-now)/60000));
  return '<div class="currency-impact-ribbon '+color+'"><b>'+escapeHtml(item.currency)+'</b><strong>'+label+'</strong><small>'+remaining+' دقیقه باقی‌مانده</small></div>';
 }).join('');
}

function renderGlobalNewsImpact(data){
  const target=$('newsUpcomingImpactBanner');if(!target)return;
  const news=(data&&data.news)||{},rows=Array.isArray(news.events)?news.events:[];
  const events=rows.filter(e=>['USD','EUR','GBP','JPY'].includes(String(e.currency||e.country||'').toUpperCase()))
    .filter(e=>eventTimeMs(e)>0||/^\d{4}-\d{2}-\d{2}$/.test(String(e.date_utc||'')))
    .sort((a,b)=>eventDisplayMs(a)-eventDisplayMs(b));
  const now=Date.now();
  const recent=events.filter(e=>now>=eventTimeMs(e)&&now-eventTimeMs(e)<30*60_000)
    .sort((a,b)=>eventTimeMs(b)-eventTimeMs(a))[0];
  const todayKey=new Date(now).toLocaleDateString('en-CA',{timeZone:'Asia/Tehran'});
  const next=events.find(e=>{
    const at=eventTimeMs(e);
    if(at>now&&String(e.time_mode||'exact').toLowerCase()==='exact'&&e.all_day!==true)return true;
    const day=String(e.date_utc||'');
    return (e.all_day===true||!at||String(e.time_mode||'').toLowerCase()!=='exact')&&day>=todayKey;
  });
  const impactLabel=e=>{const x=newsImpact(e);return x==='high'?'اثر زیاد':x==='medium'?'اثر متوسط':x==='low'?'اثر کم':'اثر نامشخص';};
  const color=e=>{const x=newsImpact(e);return x==='high'?'red':x==='medium'?'yellow':'white';};
  if(recent){
    const currency=String(recent.currency||recent.country||'').toUpperCase();
    const actual=recent.actual??'ثبت نشده',forecast=recent.forecast??recent.consensus??'—';
    const result=recent.actual!==undefined&&recent.actual!==null&&recent.actual!==''?'واقعی '+actual+' · پیش‌بینی '+forecast:'نتیجه واقعی هنوز منتشر/ثبت نشده';
    const age=Math.max(0,Math.floor((now-eventTimeMs(recent))/60000));
    target.innerHTML='<div class="news-impact-title">نوار زنده اثر خبر · واکنش پس از انتشار</div><div class="news-impact-ribbon '+color(recent)+'"><div><b>'+impactLabel(recent)+'</b><span>'+escapeHtml(currency+' · '+(recent.name||recent.title||'خبر اقتصادی'))+'</span></div><strong>'+age+' دقیقه از انتشار</strong><small>'+escapeHtml(result)+'</small></div>';
    return;
  }
  if(next){
    const currency=String(next.currency||next.country||'').toUpperCase(),at=eventTimeMs(next),left=at-now;
    const day=String(next.date_utc||'');
    const exact=at>now&&String(next.time_mode||'exact').toLowerCase()==='exact'&&next.all_day!==true;
    const mins=Math.max(1,Math.ceil(left/60000));
    const countdown=exact?(mins>=60?Math.floor(mins/60)+' ساعت و '+(mins%60)+' دقیقه':mins+' دقیقه')
      :(day===todayKey?'امروز · ساعت دقیق انتشار اعلام نشده':'تاریخ '+day+' · ساعت دقیق اعلام نشده');
    target.innerHTML='<div class="news-impact-title">نوار زنده اثر خبر · شمارش معکوس</div><div class="news-impact-ribbon '+color(next)+'"><div><b>'+impactLabel(next)+'</b><span>'+escapeHtml(currency+' · '+(next.name||next.title||'خبر اقتصادی'))+'</span></div><strong>'+(exact?'تا انتشار: ':'')+countdown+'</strong><small>این هشدار زمینه تحلیلی است و به‌تنهایی سیگنال را مسدود نمی‌کند.</small></div>';
    return;
  }
  const coverage=news.coverage_complete===true&&!news.truncated;
  target.innerHTML='<div class="news-impact-title">نوار زنده اثر خبر</div><div class="news-impact-ribbon white"><div><b>'+(coverage?'تقویم دریافت شد':'پوشش تقویم تأیید نشده')+'</b><span>'+(events.length?'رویداد زمان‌دار مرتبط فعلاً نزدیک نیست':'رویداد زمان‌دار USD/EUR/GBP/JPY در داده فعلی نیست')+'</span></div><small>'+escapeHtml(String(news.source||'منبع تقویم مشخص نشده'))+' · نبود داده به معنی نبود خبر نیست.</small></div>';
}
function renderNewsPage(data){
 const news=(data&&data.news)||{},all=Array.isArray(news.events)?news.events:[];
 const events=all.filter(e=>['USD','EUR','GBP','JPY'].includes(String(e.currency||e.country||'').toUpperCase()))
  .filter(e=>eventTimeMs(e)>0||/^\d{4}-\d{2}-\d{2}$/.test(String(e.date_utc||'')))
  .sort((a,b)=>eventDisplayMs(a)-eventDisplayMs(b));
 scheduleQuantNewsAlerts(events);
 const now=Date.now();
 const coverage=news.coverage_complete===true&&!news.truncated;
 const source=String(news.source||'منبع در snapshot مشخص نشده');
 const state=String(news.status||'unknown');
 const todayKey=new Date(now).toLocaleDateString('en-CA',{timeZone:'Asia/Tehran'});
 const eventDay=e=>{
  const at=eventTimeMs(e),mode=String(e.time_mode||'exact').toLowerCase();
  if(at>0&&mode==='exact'&&e.all_day!==true)return new Date(at).toLocaleDateString('en-CA',{timeZone:'Asia/Tehran'});
  return String(e.date_utc||'');
 };
 const todayCount=events.filter(e=>eventDay(e)===todayKey).length;
 const upcomingCount=events.filter(e=>eventDay(e)>=todayKey).length;
 const impactMotor=(lastAnalysis||{}).economic_event_impact||{};
 const motorPanel='<div class="core"><strong>موتور NEWS-IMPACT · '+escapeHtml(impactMotor.state||'در انتظار تحلیل')+'</strong><div class="small">رویدادهای بررسی‌شده: '+escapeHtml(impactMotor.events_evaluated??'—')+' · رویدادهای در انتظار نتیجه/داده: '+escapeHtml(impactMotor.events_pending_or_unresolved??'—')+'</div><div class="small">تحلیل واکنش قیمت پس از خبر، صرفاً پژوهشی است و سیگنال پایه را مسدود یا بازنویسی نمی‌کند.</div></div>';
 const header='<div class="news-coverage"><b class="'+(coverage?'goodText':'wait')+'">'+(coverage?'پوشش تقویم تأییدشده':'پوشش تقویم کامل تأیید نشده')+'</b><span>منبع: '+escapeHtml(source)+'</span><span>وضعیت: '+escapeHtml(state)+'</span><span>رویدادها: '+events.length+'</span><span>امروز: '+todayCount+'</span><span>آینده: '+upcomingCount+'</span></div>'+motorPanel;
 // Keep a visible three-level impact ribbon for 30 minutes after each release.
 // Red=high, yellow=medium, white=low. This is informational, never a signal gate.
 const recentReleases=events.filter(e=>{const at=eventTimeMs(e);return at>0&&now>=at&&now-at<30*60_000;})
  .sort((a,b)=>eventTimeMs(b)-eventTimeMs(a)).slice(0,3);
 const impactRibbon=recentReleases.map(e=>{
  const impact=newsImpact(e),currency=String(e.currency||e.country||'').toUpperCase();
  const color=impact==='high'?'red':impact==='medium'?'yellow':'white';
  const label=impact==='high'?'اثر زیاد':impact==='medium'?'اثر متوسط':impact==='low'?'اثر کم / سفید':'اثر نامشخص';
  const elapsed=Math.max(0,Math.floor((now-eventTimeMs(e))/60_000));
  const remaining=Math.max(0,30-elapsed);
  const actual=e.actual??'ثبت نشده',forecast=e.forecast??e.consensus??'—';
  const result=(e.actual!==null&&e.actual!==undefined&&e.actual!=='' )?'واقعی: '+actual+' · پیش‌بینی: '+forecast:'نتیجه واقعی هنوز در منبع ثبت نشده است';
  return '<div class="news-impact-ribbon '+color+'"><div><b>'+label+'</b><span>'+escapeHtml(currency)+' · '+escapeHtml(e.name||e.title||'خبر اقتصادی')+'</span></div><strong>'+remaining+' دقیقه از پنجره ۳۰ دقیقه‌ای باقی‌مانده</strong><small>'+escapeHtml(result)+'</small></div>';
 }).join('');
 const ribbonHtml=impactRibbon?'<div class="news-impact-stack"><div class="news-impact-title">نوار اثر خبر · فعال تا ۳۰ دقیقه پس از انتشار</div>'+impactRibbon+'</div>':'';
 if(!events.length){
  $('newsPageOutput').innerHTML=header+ribbonHtml+'<div class="empty">فعلاً رویداد زمان‌دار USD، EUR، GBP یا JPY در snapshot وجود ندارد. نبود رویداد در داده، به‌معنی نبود خبر در بازار نیست؛ پوشش منبع را بررسی کن.</div>';
  return;
 }
 const cards=events.slice(0,150).map(e=>{
  const impact=newsImpact(e),at=eventTimeMs(e),currency=String(e.currency||e.country||'').toUpperCase();
  const pairs=currency==='USD'?'EUR/USD، GBP/USD و USD/JPY':currency==='EUR'?'EUR/USD':currency==='GBP'?'GBP/USD':'USD/JPY';
  const day=String(e.date_utc||'');
  const date=at&&String(e.time_mode||'exact').toLowerCase()==='exact'&&!e.all_day?new Date(at).toLocaleString('fa-IR',{timeZone:'Asia/Tehran'}):(day?new Date(day+'T12:00:00Z').toLocaleDateString('fa-IR',{timeZone:'Asia/Tehran'}):'زمان نامشخص');
  const left=at-now;
  const allDay=e.all_day===true||!at||String(e.time_mode||e.time_precision||'').toLowerCase()!=='exact';
  const countdown=allDay?(day===todayKey?'امروز · ساعت دقیق انتشار اعلام نشده':day?'تاریخ '+day+' · ساعت دقیق اعلام نشده':'زمان دقیق اعلام نشده'):left>0?'تا انتشار: '+(left<60*60_000?Math.max(1,Math.round(left/60_000))+' دقیقه':Math.floor(left/3_600_000)+' ساعت و '+Math.floor((left%3_600_000)/60_000)+' دقیقه'):'منتشر شده / زمان گذشته';
  const label=impact==='high'?'زیاد':impact==='medium'?'متوسط':impact==='low'?'کم':'نامشخص';
  const actual=e.actual??'—',forecast=e.forecast??'—',previous=e.previous??'—';
  return '<article class="news-event-card impact-'+impact+'"><div class="news-card-head"><strong>'+escapeHtml(e.name||e.title||'رویداد اقتصادی')+'</strong><b>'+label+'</b></div><div class="small">'+currency+' · مرتبط با '+pairs+' · '+escapeHtml(date)+'</div><div class="news-countdown">'+escapeHtml(countdown)+'</div><div class="news-values"><span>واقعی: '+escapeHtml(actual)+'</span><span>پیش‌بینی: '+escapeHtml(forecast)+'</span><span>قبلی: '+escapeHtml(previous)+'</span></div><div class="small">اثر خبر باید با دادهٔ واقعی و واکنش قیمت ارزیابی شود؛ این رویداد به‌تنهایی سیگنال را مسدود نمی‌کند.</div></article>';
 }).join('');
 const alertNote=window.FXAndroidBridge?'هشدارهای بومی خبرهای پراثر در پنجره‌های ۸ ساعت، ۱ ساعت، ۳۰، ۵ و ۲ دقیقه قبل از انتشار زمان‌بندی می‌شوند.':'برای هشدار صفحه‌قفل، برنامهٔ اندروید و مجوز اعلان لازم است.';
 $('newsPageOutput').innerHTML=header+ribbonHtml+cards+'<div class="small news-alert-note">'+alertNote+'</div>';
}
function renderMarketPages(data){if(!data)return;renderGlobalNewsImpact(data);renderGlobalCurrencyImpact(data);
 const sym=$('chartSymbol')?.value||'EURUSD',tf=$('chartTimeframe')?.value||'M5',windowSize=Number($('chartWindow')?.value||60);
 cacheChartBars(data);
 const all=chartBarsFor(sym+'|'+tf,(((data.bars||{})[sym]||{})[tf])||[]);
 renderProCandleChart('chartPageOutput','chartMeta',all,sym,tf,windowSize,'chartClosedBanner');
 const symbols=['EURUSD','GBPUSD','USDJPY'];const sr=[];for(const symbol of symbols){for(const frame of ['M15','H1','H4','D1']){const rows=((((data.bars||{})[symbol]||{})[frame])||[]).slice(-80);if(rows.length<10)continue;const highs=rows.map(x=>Number(x.high)).filter(Number.isFinite),lows=rows.map(x=>Number(x.low)).filter(Number.isFinite);const resistance=Math.max(...highs),support=Math.min(...lows);const last=Number(rows[rows.length-1].close);sr.push('<div class="core"><strong>'+symbol+' · '+frame+'</strong><div class="metric"><div><small>حمایت محدوده‌ای</small><b>'+support.toFixed(symbol==='USDJPY'?3:5)+'</b></div><div><small>مقاومت محدوده‌ای</small><b>'+resistance.toFixed(symbol==='USDJPY'?3:5)+'</b></div></div><div class="small">آخرین بسته‌شدن: '+last.toFixed(symbol==='USDJPY'?3:5)+' · دامنه ۸۰ کندل</div></div>');}}$('srPageOutput').innerHTML=sr.join('')||'کندل کافی برای محاسبه سطوح وجود ندارد.';
 renderNewsPage(data);
 loadNewsIntelligence();
 const d=data.dxy||{};const trend=String(d.trend||'UNKNOWN').toUpperCase();const pairBias=trend==='BUY'?'فشار احتمالی نزولی بر EUR/USD و GBP/USD و صعودی بر USD/JPY':trend==='SELL'?'فشار احتمالی صعودی بر EUR/USD و GBP/USD و نزولی بر USD/JPY':'جهت معنادار برای جفت‌ارزها تأیید نشده';const levels=d.levels||{};const supports=d.supports||d.support||levels.support||[];const resistances=d.resistances||d.resistance||levels.resistance||[];const list=v=>Array.isArray(v)?v:(v==null?[]:[v]);const fmt=v=>typeof v==='object'&&v!==null?(v.name?String(v.name)+': '+String(v.value??v.price??'—'):String(v.value??v.price??JSON.stringify(v))):String(v);const supportHtml=list(supports).map((v,i)=>'<span class="dxy-level"><b>'+(v.name||('S'+(i+1)))+'</b><strong>'+escapeHtml(fmt(v))+'</strong></span>').join('')||'<span class="small">سطوح حمایت از منبع دریافت نشد</span>';const resistanceHtml=list(resistances).map((v,i)=>'<span class="dxy-level"><b>'+(v.name||('R'+(i+1)))+'</b><strong>'+escapeHtml(fmt(v))+'</strong></span>').join('')||'<span class="small">سطوح مقاومت از منبع دریافت نشد</span>';const ctx=(lastMarketReport||{}).context||{};const unavailable=ctx.dxy?.state||'منبع DXY هنوز داده معتبر برنگردانده است';const stamp=d.ts?new Date(Number(d.ts)).toLocaleString('fa-IR',{timeZone:'Asia/Tehran'}):'زمان ثبت نشده';const ready=Number(d.value??d.last??d.price)>0&&d.source;const cls=trend==='BUY'?'dxy-trend-up':trend==='SELL'?'dxy-trend-down':'dxy-trend-neutral';$('dxyPageOutput').innerHTML='<div class="dxy-outlook"><div class="metric"><div><small>شاخص دلار · DXY</small><b>'+escapeHtml(d.value??d.last??d.price??'—')+'</b></div><div><small>روند شاخص</small><b class="'+cls+'">'+escapeHtml(trend==='BUY'?'صعودی / تقویت دلار':trend==='SELL'?'نزولی / تضعیف دلار':trend)+'</b></div><div><small>تایم‌فریم</small><b>'+escapeHtml(d.timeframe||'—')+'</b></div><div><small>منبع</small><b>'+escapeHtml(d.source||'—')+'</b></div></div><div class="dxy-outlook-title"><strong class="'+cls+'">'+(ready?'تحلیل زمینه‌ای DXY':'داده شاخص دلار در انتظار منبع معتبر')+'</strong><span class="small">'+escapeHtml(stamp)+'</span></div><div class="small">'+escapeHtml(ready?pairBias:unavailable)+'</div><div class="dxy-level-groups"><section><b class="dxy-support-title">حمایت‌ها</b><div class="dxy-level-list">'+supportHtml+'</div></section><section><b class="dxy-resistance-title">مقاومت‌ها</b><div class="dxy-level-list">'+resistanceHtml+'</div></section></div><small>جهت DXY صرفاً زمینه کلان است؛ به‌تنهایی سیگنال ورود یا توقف معامله ایجاد نمی‌کند.</small></div>';
 const dxyWindow=Number($('dxyChartWindow')?.value||60);renderProCandleChart('dxyChartOutput','dxyChartMeta',chartBarsFor('DXY|H1',d.bars||[]),'DXY','H1',dxyWindow,'dxyClosedBanner');
}
$('newsRefreshButton')?.addEventListener('click',async()=>{const b=$('newsRefreshButton');if(b){b.disabled=true;b.textContent='در حال دریافت…';}try{await loadLatestMarketData();if(snapshot)renderNewsPage(snapshot);}finally{if(b){b.disabled=false;b.textContent='به‌روزرسانی اخبار و تقویم';}}});
$('chartSymbol')?.addEventListener('change',()=>renderMarketPages(snapshot));$('chartTimeframe')?.addEventListener('change',()=>renderMarketPages(snapshot));$('chartWindow')?.addEventListener('change',()=>renderMarketPages(snapshot));$('dxyChartWindow')?.addEventListener('change',()=>renderMarketPages(snapshot));
function renderEight(r){
 const core=r.eight_core||{},summary=core.summary||core,pieces=[];
 const predictive=r.quant_predictive_models||{};
 const cycleNames={SCALP:'اسکالپ M15',SWING:'سوئینگ H1',MULTI_DAY:'چندروزه D1'};
 for(const [symbol,cycles] of Object.entries(predictive)){
  for(const [cycle,report] of Object.entries(cycles||{})){
   const rows=Object.entries(report.outputs||{}).map(([name,value])=>{
    const p=value.probabilities||{};
    const probabilities=p.UP!==undefined?'صعود '+(p.UP*100).toFixed(1)+'٪ · نزول '+(p.DOWN*100).toFixed(1)+'٪ · خنثی '+(p.FLAT*100).toFixed(1)+'٪':'وزن آموزش‌دیده و تأییدشده موجود نیست';
    const direction=value.direction==='BUY'?'خروجی مستقل: BUY':value.direction==='SELL'?'خروجی مستقل: SELL':'خروجی مستقل: WAIT';
    const state=value.state==='READY'?'آماده · پژوهشی':value.state==='ERROR'?'خطای مدل':'وزن تأییدشده نصب نیست';
    return '<div class="row"><b>'+escapeHtml(name)+'</b><span>'+escapeHtml(state)+' · '+escapeHtml(direction)+'</span></div><div class="small">'+escapeHtml(probabilities)+(value.confidence!==null&&value.confidence!==undefined?' · اطمینان مدل '+(value.confidence*100).toFixed(1)+'٪':'')+' · بدون رأی معاملاتی</div>';
   }).join('');
   pieces.push('<div class="core"><strong>موتورهای مستقل · '+escapeHtml(symbol)+' · '+escapeHtml(cycleNames[cycle]||cycle)+'</strong><div class="small">وضعیت چرخه: '+escapeHtml(report.state||'WAIT')+'</div>'+rows+'</div>');
  }
 }
 const expertNames={trend:'روند',mean_reversion:'بازگشت به میانگین',volume:'حجم و فعالیت',macro:'کلان و اخبار',intermarket:'بین‌بازاری'};
 for(const [sym,item] of Object.entries(r.symbols||{})){
  pieces.push('<div class="core"><strong>'+escapeHtml(sym)+'</strong><div>'+escapeHtml((item.signals||[]).length+' سیگنال')+'</div><div class="small">'+escapeHtml((item.blocked_reasons||[]).join('؛ ')||item.market_status||'بدون مانع ثبت‌شده')+'</div></div>');
  const moe=item.fx_moe||{},experts=moe.experts||{};
  if(moe.version){
   const lines=[];
   for(const name of Object.keys(expertNames)){
    const value=experts[name]||{},selected=name==='trend'?(value.H4||value.H1||{}):name==='mean_reversion'?(value.H1||{}):name==='volume'?(value.H1||{}):value;
    lines.push('<div class="row"><b>'+expertNames[name]+'</b><span>'+(!selected.available?'بدون داده معتبر':('امتیاز '+Number(selected.score||0).toFixed(2)))+'</span></div>');
   }
   const causal=moe.causal_diagnostics||{};
   pieces.push('<div class="core"><strong>'+escapeHtml(sym)+' · پنج خبره و Meta-Learner</strong><div class="small">رژیم: '+escapeHtml(moe.regime||'نامشخص')+' · وزن‌دهی تطبیقی بر اساس رژیم؛ بدون اجماع اجباری</div>'+lines.join('')+'<div class="small">Alpha: '+escapeHtml(moe.alpha_beta?.alpha??'—')+' · Beta: '+escapeHtml(moe.alpha_beta?.beta??'—')+'</div><div class="small">علّیت: '+escapeHtml(causal.state||'در انتظار')+' · افزایش R²: '+escapeHtml(causal.granger_style_r2_lift??'—')+' · Transfer Entropy: '+escapeHtml(causal.transfer_entropy_nats??'—')+'</div><div class="small">این آزمون‌ها تشخیصی‌اند، اثبات علت نیستند. وزن‌های Meta-Learner هنوز با نتایج معاملات آموزش ندیده‌اند.</div></div>');
  }
 }
 pieces.push('<div class="core"><strong>Overlay هشت‌هسته‌ای</strong><pre>'+escapeHtml(JSON.stringify(summary,null,2))+'</pre></div>');
 pieces.push('<div class="small">اجرای خودکار معامله: خاموش · محدوده محصول: EUR/USD، GBP/USD و USD/JPY · حالت پژوهشی: '+escapeHtml(r.comparison_mode||'SHADOW_ONLY')+'</div>');
 return pieces.join('');
}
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
function renderIndependentModelPredictions(symbol,cycle){
 const report=((((lastAnalysis||{}).quant_predictive_models||{})[symbol]||{})[cycle]||{});
 const names={'CNN-BiLSTM':'CNN-BiLSTM','XGBoost':'XGBoost'};
 const rows=Object.entries(report.outputs||{}).map(([name,value])=>{
  const p=value.probabilities||{};
  const probs=p.UP!==undefined?'صعود '+(p.UP*100).toFixed(1)+'٪ · نزول '+(p.DOWN*100).toFixed(1)+'٪ · خنثی '+(p.FLAT*100).toFixed(1)+'٪':'وزن آموزش‌دیده و تأییدشده روی سرور موجود نیست.';
  const direction=value.direction==='BUY'?'BUY':value.direction==='SELL'?'SELL':'WAIT';
  const state=value.state==='READY'?'آماده · پژوهشی':value.state==='ERROR'?'خطای مدل':'آموزش/اعتبارسنجی/وزن در دسترس نیست';
  return '<div class="core"><strong>'+escapeHtml(names[name]||name)+' · '+escapeHtml(state)+'</strong><div class="metric"><div><small>خروجی مستقل</small><b>'+direction+'</b></div><div><small>اطمینان</small><b>'+(value.confidence==null?'—':(value.confidence*100).toFixed(1)+'٪')+'</b></div></div><div class="small">'+escapeHtml(probs)+'</div><div class="small">این خروجی پژوهشی است و رأی معاملاتی ندارد.</div></div>';
 }).join('');
 return '<div class="core"><strong>'+escapeHtml(symbol)+' · '+escapeHtml(cycle)+'</strong><div class="small">وضعیت: '+escapeHtml(report.state||'در انتظار تحلیل')+'</div></div>'+(rows||'<div class="empty">مدل آموزش‌دیده و اعتبارسنجی‌شده برای این جفت‌ارز و افق روی سرور نصب نشده است؛ خروجی ساختگی تولید نمی‌شود.</div>');
}
$('runModels').onclick=()=>{
 const symbol=$('modelSymbol').value,cycle=$('modelCycle').value;
 const item=((lastAnalysis||{}).symbols||{})[symbol]||{};
 $('modelOutput').innerHTML=renderIndependentModelPredictions(symbol,cycle)+renderCompositeBrain(item.predictive_brain||((item.research_forecasts||{}).composite_brain));
};
async function diagnostics(){
 try{
  const [health,info]=await Promise.all([api('/health'),api('/api/quant/diagnostics')]);
  status('سرور متصل است',true);
  $('buildMode').textContent='سرویس: '+health.service+' · اجرای معامله خودکار: خاموش';
  const modelRows=Object.entries(info.predictive_models||{}).map(([name,value])=>'<div class="row"><b>'+escapeHtml(name)+'</b><span>'+escapeHtml(typeof value==='string'?value:(value.status||value.state||'وضعیت بررسی شد'))+'</span></div>').join('');
  $('modelReadiness').innerHTML=modelRows||'<div class="small">گزارش آمادگی مدل‌ها دریافت شد.</div>';
  $('statusPageOutput').innerHTML='<div class="row"><b>دریافت خودکار بازار</b><span class="'+(info.market_polling_active&&info.market_cache_available?'goodText':'wait')+'">'+(info.market_polling_active&&info.market_cache_available?'فعال':'در انتظار داده')+'</span></div><div class="row"><b>تحلیل هشت‌هسته‌ای</b><span class="'+(info.automatic_analysis_available?'goodText':'wait')+'">'+(info.automatic_analysis_available?'آماده':'در انتظار تحلیل')+'</span></div><div class="row"><b>تاریخچه سیگنال</b><span class="goodText">'+(info.signal_history_enabled?'فعال':'غیرفعال')+'</span></div><div class="row"><b>OBSERVER و بازخورد وتوها</b><span class="'+(info.observer_feedback_enabled?'goodText':'wait')+'">'+(info.observer_feedback_enabled?'فعال':'غیرفعال')+'</span></div><div class="row"><b>کمیته خروج عملیاتی</b><span class="'+(info.exit_committee_version?'goodText':'wait')+'">'+escapeHtml(info.exit_committee_version||'در دسترس نیست')+'</span></div><div class="row"><b>منبع زمینهٔ کلان ELIA QUANT</b><span>'+(info.market_context_source_configured?'اختیاری، متصل':'منابع مستقل BiQuote و Dukascopy')+'</span></div><div class="small">وضعیت تحلیل: '+escapeHtml(info.automatic_analysis_state||'نامشخص')+' · فاصله دریافت: '+escapeHtml(info.market_poll_interval_seconds||'—')+' ثانیه</div>';
  $('systemInfo').textContent='ELIA QUANT متصل است · تحلیل خودکار '+(info.automatic_analysis_available?'آماده':'در انتظار')+' · اجرای معامله خودکار خاموش';
  $('apiOrigin').textContent='مبدأ API: '+(cfg.apiBaseUrl||location.origin)+' · منبع بازار ELIA QUANT: '+(info.market_context_source_configured?'زمینه اختیاری تنظیم‌شده':'BiQuote و Dukascopy مستقل');
 }catch(e){
  status('اتصال برقرار نیست',false);
  $('buildMode').textContent=e.message;
  $('modelReadiness').textContent=e.message;
  $('systemInfo').textContent=e.message;
  $('statusPageOutput').textContent='وضعیت سرور در دسترس نیست.';
 }
}
$('checkServer').onclick=diagnostics;$('healthAgain').onclick=diagnostics;
$('loadLedger').onclick=async()=>{try{const r=await api('/api/quant/ledger/metrics');show('ledgerOutput',r);}catch(e){show('ledgerOutput','دفتر ارزیابی در دسترس نیست: '+e.message);}};

function ledgerIds(){try{return JSON.parse(localStorage.getItem('elia_quant_ledger_ids')||'[]');}catch(_){return [];}}
function refreshLedgerSelect(){
 const ids=ledgerIds();$('ledgerForecastId').innerHTML=ids.length?ids.map(x=>'<option value="'+escapeHtml(x.id)+'">'+escapeHtml(x.symbol+' · '+x.horizon+' · '+x.id.slice(0,8))+'</option>').join(''):'<option value="">هنوز پیش‌بینی ثبت نشده</option>';
}
$('saveLedgerKey').onclick=()=>{const key=$('ledgerKey').value.trim();if(!key){localStorage.removeItem('elia_quant_ledger_key');show('ledgerKeyStatus','کلید دفتر از این گوشی پاک شد.');return;}localStorage.setItem('elia_quant_ledger_key',key);$('ledgerKey').value='';show('ledgerKeyStatus','کلید دسترسی دفتر فقط روی همین گوشی ذخیره شد.');};
$('resolveForecast').onclick=async()=>{
 try{
  const id=$('ledgerForecastId').value;const value=Number($('outcomeReturn').value);
  if(!id)throw new Error('ابتدا یک شناسه پیش‌بینی انتخاب کن.');
  if(!Number.isFinite(value))throw new Error('بازده واقعی باید عدد معتبر باشد؛ مثلاً 0.001 یا -0.0008.');
  const result=await api('/api/quant/ledger/'+encodeURIComponent(id)+'/resolve',{outcome_return:value});
  show('ledgerOutput',result);$('outcomeReturn').value='';
 }catch(e){show('ledgerOutput','خطا در ثبت نتیجه: '+e.message);}
};


const MT4_SETTINGS_KEY='elia_quant_mt4_settings_v1';
const mt4Fields=['mt4Broker','mt4Server','mt4Account','mt4AccountType','mt4Capital','mt4MaxPositions','mt4LotMode','mt4RiskScalp','mt4RiskSwing','mt4RiskMulti','mt4FixedLots','mt4AutoTrading','mt4ProfitTarget','mt4MaxLoss','mt4DailyProfit','mt4DailyLoss','mt4WeeklyProfit','mt4WeeklyLoss','mt4EnableScalp','mt4EnableSwing','mt4EnableMulti','mt4MaxSpread','mt4Slippage','mt4PollSeconds','mt4EnableScalp','mt4EnableSwing','mt4EnableMulti','mt4MagicNumber','mt4DeviationScalp','mt4DeviationSwing','mt4DeviationMulti','mt4BreakEven','mt4BreakEvenR','mt4Trailing','mt4TrailAtR','mt4TrailDistanceR'];
function readMt4Settings(){try{return JSON.parse(localStorage.getItem(MT4_SETTINGS_KEY)||'{}')}catch(_){return {}}}
function loadMt4Settings(){
 const data=readMt4Settings();
 mt4Fields.forEach(id=>{const el=$(id);if(!el)return;if(el.type==='checkbox')el.checked=!!data[id];else if(data[id]!==undefined)el.value=data[id];});
 if(Object.keys(data).length)$('mt4SettingsStatus').textContent='تنظیمات ذخیره‌شده روی همین گوشی بارگذاری شد.';
}
function collectMt4Settings(){
 const data={schema:1,updatedAt:new Date().toISOString()};
 mt4Fields.forEach(id=>{const el=$(id);if(el)data[id]=el.type==='checkbox'?el.checked:el.value.trim();});
 return data;
}
function validateMt4Settings(d){
 const required=['mt4Broker','mt4Server','mt4Account','mt4AccountType','mt4Capital','mt4MaxPositions','mt4LotMode','mt4ProfitTarget','mt4MaxLoss','mt4DailyProfit','mt4DailyLoss','mt4WeeklyProfit','mt4WeeklyLoss','mt4MaxSpread','mt4Slippage','mt4PollSeconds','mt4MagicNumber','mt4DeviationScalp','mt4DeviationSwing','mt4DeviationMulti','mt4BreakEvenR','mt4TrailAtR','mt4TrailDistanceR','mt4EnableScalp','mt4EnableSwing','mt4EnableMulti','mt4AutoTrading'];
 for(const id of required)if(d[id]==='')throw new Error('فیلد الزامی تکمیل نشده: '+id);
 const nums=['mt4Capital','mt4MaxPositions','mt4RiskScalp','mt4RiskSwing','mt4RiskMulti','mt4FixedLots','mt4ProfitTarget','mt4MaxLoss','mt4DailyProfit','mt4DailyLoss','mt4WeeklyProfit','mt4WeeklyLoss','mt4MaxSpread','mt4Slippage','mt4PollSeconds','mt4MagicNumber','mt4DeviationScalp','mt4DeviationSwing','mt4DeviationMulti','mt4BreakEvenR','mt4TrailAtR','mt4TrailDistanceR'];
 for(const id of nums)if(d[id]!==''&&(!Number.isFinite(Number(d[id]))||Number(d[id])<0))throw new Error('مقدار عددی نامعتبر: '+id);
 if(d.mt4LotMode==='RISK'&&['mt4RiskScalp','mt4RiskSwing','mt4RiskMulti'].some(id=>d[id]===''||Number(d[id])<=0))throw new Error('در روش درصد ریسک، ریسک هر سه سبک را وارد کن.');
 if(d.mt4LotMode==='FIXED'&&(d.mt4FixedLots===''||Number(d.mt4FixedLots)<=0))throw new Error('حجم ثابت لات را وارد کن.');
 if(Number(d.mt4Capital)<=0||Number(d.mt4MaxLoss)<=0||Number(d.mt4MaxPositions)<1||Number(d.mt4PollSeconds)<1||Number(d.mt4MagicNumber)<1||Number(d.mt4MaxSpread)<1)throw new Error('تعداد پوزیشن، فاصله بررسی، Magic Number و اسپرد باید مثبت باشند.');
 if(!/^\d+$/.test(d.mt4Account))throw new Error('شماره حساب MT4 باید فقط شامل رقم باشد.');
 if(['mt4RiskScalp','mt4RiskSwing','mt4RiskMulti'].some(id=>d[id]!==''&&Number(d[id])>100))throw new Error('درصد ریسک هر سبک نمی‌تواند بیش از ۱۰۰ باشد.');
 if(Number(d.mt4MaxLoss)>100||Number(d.mt4DailyLoss)>100||Number(d.mt4WeeklyLoss)>100||Number(d.mt4DailyProfit)>100||Number(d.mt4WeeklyProfit)>100)throw new Error('درصد توقف سود/زیان باید حداکثر ۱۰۰ باشد.');
 if(Number(d.mt4MaxPositions)>50||Number(d.mt4PollSeconds)>60||Number(d.mt4MaxSpread)>1000||Number(d.mt4Slippage)>500)throw new Error('یکی از محدودیت‌های تعداد پوزیشن، فاصله بررسی، اسپرد یا لغزش خارج از محدوده است.');
 if(d.mt4AccountType!=='DEMO'&&d.mt4AccountType!=='REAL')throw new Error('نوع حساب را انتخاب کن.');

}
function saveMt4Settings(){
 try{const d=collectMt4Settings();validateMt4Settings(d);localStorage.setItem(MT4_SETTINGS_KEY,JSON.stringify(d));$('mt4SettingsStatus').textContent='تمام تنظیمات با موفقیت روی همین گوشی ذخیره شد. برای ساخت فایل MT4 از دکمه دریافت فایل استفاده کن.';}
 catch(e){$('mt4SettingsStatus').textContent=e.message;}
}
function buildMt4Set(d){
 const v={
  ELIA_API_BASE:(cfg.apiBaseUrl||location.origin),ELIA_API_TOKEN:'',
  RequireExactAccount:true,ExpectedAccountNumber:d.mt4Account,ExpectedServer:d.mt4Server,
  PollSeconds:d.mt4PollSeconds,SlippagePoints:d.mt4Slippage,MaxSpreadPoints:d.mt4MaxSpread,
  MagicNumber:d.mt4MagicNumber,EnableAutoTrading:d.mt4AutoTrading==='true',
  EnableScalp:d.mt4EnableScalp==='true',EnableSwing:d.mt4EnableSwing==='true',EnableMultiDay:d.mt4EnableMulti==='true',
  UseRiskPercent:d.mt4LotMode==='RISK',RiskPercentScalp:d.mt4RiskScalp||0,RiskPercentSwing:d.mt4RiskSwing||0,RiskPercentMultiDay:d.mt4RiskMulti||0,
  FixedLots:d.mt4FixedLots||0,ReferenceCapital:d.mt4Capital,TotalProfitTargetPercent:d.mt4ProfitTarget,TotalMaxLossPercent:d.mt4MaxLoss,
  DailyProfitStopPercent:d.mt4DailyProfit,DailyLossStopPercent:d.mt4DailyLoss,WeeklyProfitStopPercent:d.mt4WeeklyProfit,WeeklyLossStopPercent:d.mt4WeeklyLoss,
  MaxOpenPositions:d.mt4MaxPositions,MaxEntryDeviationScalpPips:d.mt4DeviationScalp,MaxEntryDeviationSwingPips:d.mt4DeviationSwing,MaxEntryDeviationMultiDayPips:d.mt4DeviationMulti,
  EnableBreakEven:d.mt4BreakEven,BreakEvenAtR:d.mt4BreakEvenR,EnableTrailing:d.mt4Trailing,TrailAtR:d.mt4TrailAtR,TrailDistanceR:d.mt4TrailDistanceR,
  AllowLiveAccount:d.mt4AccountType==='REAL',AllowDemoAccount:d.mt4AccountType==='DEMO'
 };
 return Object.entries(v).map(([k,val])=>k+'='+((typeof val==='boolean')?(val?'true':'false'):String(val))+'||0||0||0||N').join('\r\n')+'\r\n';
}
$('saveMt4Settings').onclick=saveMt4Settings;
$('exportMt4Set').onclick=()=>{
 try{
  const d=collectMt4Settings();validateMt4Settings(d);localStorage.setItem(MT4_SETTINGS_KEY,JSON.stringify(d));
  if(d.mt4AccountType==='REAL'&&d.mt4AutoTrading==='true'&&!confirm('حساب REAL و اجرای خودکار را انتخاب کرده‌ای. این فایل اجازه اجرای EA روی حساب واقعی را می‌دهد. ادامه می‌دهی؟'))return;
  const content=buildMt4Set(d),filename='ELIA_QUANT_MT4_'+d.mt4AccountType+'.set';
  const bridge=window.FXAndroidBridge;
  if(bridge&&typeof bridge.saveTextFile==='function'&&bridge.saveTextFile(filename,content)){
   $('mt4SettingsStatus').textContent='پنجره ذخیره فایل باز شد. فایل .set را در گوشی ذخیره کن؛ کلید محرمانه API عمداً خالی است.';
  }else{
   const blob=new Blob([content],{type:'text/plain;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');
   a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
   $('mt4SettingsStatus').textContent='فایل تنظیمات MT4 ساخته شد. کلید ELIA_API_TOKEN عمداً خالی است؛ توکن محرمانه را فقط داخل MT4 روی VPS وارد کن.';
  }
 }catch(e){$('mt4SettingsStatus').textContent=e.message;}
};
loadMt4Settings();

refreshLedgerSelect();

renderAutoArchivedSignals();
setInterval(archiveLiveSignalCards,10000);
window.testNativeNotification=function(){const b=window.FXAndroidBridge;if(!b){alert('اعلان بومی فقط در برنامه اندروید در دسترس است.');return;}try{if(!b.hasNotificationPermission()){b.requestNotificationPermission();alert('اجازه نمایش اعلان را در پنجره اندروید فعال کن؛ سپس دوباره همین دکمه را بزن.');return;}b.showNotification('ELIA QUANT','اعلان‌ها فعال هستند؛ هشدار سیگنال جدید نیز ارسال می‌شود.');}catch(e){alert('اعلان در دسترس نیست: '+e.message);}};
{const cached=snapshotFromChartCache();if(cached&&!snapshot){snapshot=cached;try{renderMarketPages(snapshot);}catch(_){}}}
if(cfg.offlineMode){status('پیش‌نمایش آفلاین',false);$('buildMode').textContent='نسخه پیش‌نمایش آفلاین · برای داده زنده باید نسخه آنلاین و سرور مستقل فعال باشد.';$('modelReadiness').textContent='اتصال سرور تنظیم نشده است.';$('systemInfo').textContent='بدون اتصال سرور، هیچ پیش‌بینی زنده یا سیگنال معاملاتی تولید نمی‌شود.';$('apiOrigin').textContent='API: پیکربندی نشده';}
else {diagnostics();loadLatestMarketData();loadLatestAutomaticSignals();loadSignalHistory();loadScanHistory();loadObserverReport();}
})();
// ELIA QUANT 1.3.8: market history timestamps are normalized before chart labels.
