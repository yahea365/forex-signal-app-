(function(){
'use strict';
const $=id=>document.getElementById(id);
let snapshot=null,lastAnalysis=null,lastForecast=null;
const cfg=window.FX_RUNTIME_CONFIG||{};
const api=async(path,body)=>{
 if(cfg.offlineMode||cfg.backendStatus==='not_configured')throw new Error('این نسخه پیش‌نمایش آفلاین است؛ تحلیل زنده به سرور ELIA QUANT نیاز دارد.');
 const url=(cfg.apiBaseUrl||location.origin)+path;
 const r=await fetch(url,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,cache:'no-store'});
 const data=await r.json().catch(()=>({detail:'پاسخ سرور قابل خواندن نیست.'}));
 if(!r.ok)throw new Error(data.detail||('HTTP '+r.status));
 return data;
};
function show(id,value){$(id).textContent=typeof value==='string'?value:JSON.stringify(value,null,2);}
function escapeHtml(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function status(text,good){$('connection').textContent=text;$('connection').className='pill '+(good?'good':'bad');}
function activeTab(name){document.querySelectorAll('[data-tab]').forEach(x=>x.classList.toggle('active',x.dataset.tab===name));document.querySelectorAll('[data-panel]').forEach(x=>x.hidden=x.dataset.panel!==name);}
document.querySelectorAll('[data-tab]').forEach(x=>x.onclick=()=>activeTab(x.dataset.tab));
function sampleTemplate(){return {bars:{EURUSD:{M5:[],M15:[],H1:[],H4:[],D1:[]},GBPUSD:{M5:[],M15:[],H1:[],H4:[],D1:[]}},quotes:{EURUSD:{bid:0,ask:0,ts:0,source:'provider'},GBPUSD:{bid:0,ask:0,ts:0,source:'provider'}},dxy:{status:'unknown',trend:'UNKNOWN'},news:{status:'unknown',events:[]},rate_differentials:{}};}
function parseSnapshot(){const raw=$('snapshotInput').value.trim();if(!raw)throw new Error('ابتدا فایل JSON را انتخاب یا داده را در کادر وارد کن.');const data=JSON.parse(raw);if(!data||typeof data!=='object'||!data.bars)throw new Error('ساختار snapshot معتبر نیست؛ بخش bars وجود ندارد.');snapshot=data;$('snapshotStatus').textContent='Snapshot خوانده شد؛ نمادها: '+Object.keys(data.bars).join('، ');return data;}
$('loadFile').onclick=async()=>{try{const f=$('snapshotFile').files[0];if(!f)throw new Error('فایل JSON را انتخاب کن.');$('snapshotInput').value=await f.text();parseSnapshot();}catch(e){show('snapshotStatus',e.message);}};
$('snapshotFile').onchange=()=>{const f=$('snapshotFile').files[0];if(f)$('snapshotStatus').textContent='انتخاب شد: '+f.name+' · برای بارگذاری دکمه خواندن فایل را بزن.';};
$('runEight').onclick=async()=>{try{const data=snapshot||parseSnapshot();$('eightCoreOutput').textContent='تحلیل هشت‌هسته‌ای در حال اجرا…';const result=await api('/api/quant/eight-core',{snapshot:data});lastAnalysis=result;renderAnalysis(result);$('eightCoreOutput').innerHTML=renderEight(result);}catch(e){show('eightCoreOutput','خطا: '+e.message);}};
$('runForecast').onclick=async()=>{try{const data=snapshot||parseSnapshot();$('forecastOutput').textContent='محاسبه توزیع احتمالاتی…';const result=await api('/api/quant/forecast',{snapshot:data});lastForecast=result;$('forecastOutput').innerHTML=renderForecast(result);}catch(e){show('forecastOutput','خطا: '+e.message);}};
function renderAnalysis(r){for(const [sym,prefix] of [['EURUSD','eur'],['GBPUSD','gbp']]){const item=((r.symbols||{})[sym]||{});const signals=item.signals||[];$ (prefix+'State').textContent=signals.length?signals.map(s=>s.direction+' · '+(s.cycle||s.strategy||'SETUP')).join(' | '):'WAIT · سیگنال تأییدشده‌ای وجود ندارد';$(prefix+'Detail').textContent=(item.blocked_reasons||[]).join(' | ')||'وضعیت: '+(item.market_status||item.status||'نامشخص')+' · تعداد سیگنال: '+signals.length;}}
function renderEight(r){const core=r.eight_core||{};const summary=core.summary||core;const pieces=[];
 for(const [sym,item] of Object.entries(r.symbols||{}))pieces.push('<div class="core"><strong>'+escapeHtml(sym)+'</strong><div>'+escapeHtml((item.signals||[]).length+' سیگنال')+'</div><div class="small">'+escapeHtml((item.blocked_reasons||[]).join('؛ ')||item.market_status||'بدون مانع ثبت‌شده')+'</div></div>');
 pieces.push('<div class="core"><strong>Overlay هشت‌هسته‌ای</strong><pre>'+escapeHtml(JSON.stringify(summary,null,2))+'</pre></div>');
 pieces.push('<div class="small">اجرای خودکار معامله: خاموش · حالت پژوهشی: '+escapeHtml(r.comparison_mode||'SHADOW_ONLY')+'</div>');
 return pieces.join('');}
function renderForecast(r){const out=[];for(const [sym,item] of Object.entries(r.symbols||{})){out.push('<div class="core"><strong>'+escapeHtml(sym)+'</strong> · '+escapeHtml(item.state||'WAIT')+' · رژیم: '+escapeHtml((item.regime||{}).state||'نامشخص')+'</div>');for(const [h,v] of Object.entries(item.horizons||{})){if(v.status)out.push('<div class="metric"><div><small>'+escapeHtml(h)+' · جهت</small><b>'+escapeHtml(v.direction)+'</b></div><div><small>احتمال صعود</small><b>'+escapeHtml(v.model_probability_up_pct)+'%</b></div><div><small>احتمال نزول</small><b>'+escapeHtml(v.model_probability_down_pct)+'%</b></div><div><small>عدم‌قطعیت ۱σ</small><b>'+escapeHtml(v.uncertainty_pct_1sigma)+'%</b></div></div>');}}
 return out.join('')||'<div class="empty">داده کافی برای پیش‌بینی وجود ندارد.</div>';}
$('runModels').onclick=async()=>{try{const data=snapshot||parseSnapshot();const symbol=$('modelSymbol').value,cycle=$('modelCycle').value;const out=await api('/api/quant/models/predict',{snapshot:data,symbol,cycle});$('modelOutput').innerHTML='<pre>'+escapeHtml(JSON.stringify(out,null,2))+'</pre>'; }catch(e){show('modelOutput','خطا: '+e.message);}};
async function diagnostics(){try{const [health,info]=await Promise.all([api('/health'),api('/api/quant/diagnostics')]);status('سرور متصل است',true);$('buildMode').textContent='سرویس: '+health.service+' · اجرای معامله خودکار: خاموش';$('modelReadiness').innerHTML='<pre>'+escapeHtml(JSON.stringify(info.predictive_models,null,2))+'</pre>';$('systemInfo').innerHTML='<pre>'+escapeHtml(JSON.stringify(info,null,2))+'</pre>';$('apiOrigin').textContent='مبدأ API: '+(cfg.apiBaseUrl||location.origin);}catch(e){status('اتصال برقرار نیست',false);$('buildMode').textContent=e.message;$('modelReadiness').textContent=e.message;$('systemInfo').textContent=e.message;}}
$('checkServer').onclick=diagnostics;$('healthAgain').onclick=diagnostics;
$('loadLedger').onclick=async()=>{try{const r=await api('/api/quant/ledger/metrics');show('ledgerOutput',r);}catch(e){show('ledgerOutput','دفتر ارزیابی در دسترس نیست: '+e.message);}};
$('copyTemplate').onclick=()=>{$('template').hidden=!$('template').hidden;$('template').textContent=JSON.stringify(sampleTemplate(),null,2);};
window.testNativeNotification=function(){const b=window.FXAndroidBridge;if(!b){alert('اعلان بومی فقط در برنامه اندروید در دسترس است.');return;}try{if(!b.hasNotificationPermission())b.requestNotificationPermission();b.showNotification('ELIA QUANT','اعلان آزمایشی برنامه فعال است.');}catch(e){alert('اعلان در دسترس نیست: '+e.message);}};
if(cfg.offlineMode){status('پیش‌نمایش آفلاین',false);$('buildMode').textContent='نسخه پیش‌نمایش آفلاین · برای داده زنده باید نسخه آنلاین و سرور مستقل فعال باشد.';$('modelReadiness').textContent='اتصال سرور تنظیم نشده است.';$('systemInfo').textContent='بدون اتصال سرور، هیچ پیش‌بینی زنده یا سیگنال معاملاتی تولید نمی‌شود.';$('apiOrigin').textContent='API: پیکربندی نشده';}
else diagnostics();
})();