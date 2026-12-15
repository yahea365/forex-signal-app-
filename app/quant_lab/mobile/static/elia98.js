(function(){'use strict';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function refreshResearchEngines(){
 const target=$('researchEngineGrid');
 if(!target)return;
 try{
  const response=await fetch('/api/elia98/research-engines',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  const labels={E1:'دینامیک قیمت',E2:'ساختار موج',E3:'موجک',E4:'نقاط چرخش',E5:'رژیم و چرخه',E6:'پیش‌بینی آماری یک کندل',E7:'زمینه بین‌بازاری',E8:'عدم‌قطعیت'};
  target.innerHTML=(data.outputs||[]).map(item=>{
   const detail=item.metrics||item.wave_state||item.wavelet||(item.turning_risk?{risk:item.turning_risk,candidates:item.turning_point_candidates}:null)||item.regime||(item.next_bar_baseline?{baseline:item.next_bar_baseline,probabilistic_price_path:item.probabilistic_price_path}:null)||item.cross_market||item.uncertainty_diagnostics||{};
   return '<div class="elia98-output-row"><b>'+esc(item.engine_id)+' · '+esc(labels[item.engine_id]||item.engine_name||'')+'</b>'+
    '<small>'+esc(item.symbol)+' · '+esc(item.horizon)+' · '+esc(item.timeframe)+' · '+esc(item.state)+'</small>'+
    '<small>'+esc(JSON.stringify(detail))+'</small>'+
    '<span class="elia98-wait">RESEARCH ONLY · NOT VALIDATED</span></div>';
  }).join('')||'<p class="elia98-muted">خروجی پژوهشی موجود نیست.</p>';
 }catch(error){target.innerHTML='<p class="elia98-muted">موتورهای پژوهشی بارگذاری نشدند: '+esc(error.message)+'</p>';}
}
async function refreshResearchLedger(){
 const target=$('researchLedger');
 if(!target)return;
 try{
  const response=await fetch('/api/elia98/research-manifest',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const manifest=await response.json();
  const families=manifest.scientific_families||[];
  const methods=manifest.method_identity_ledger||{};
  const architecture=manifest.research_architecture||{};
  const methodRows=architecture.methods||[];
  const blocks=manifest.additional_research_blocks||[];
  const audit=manifest.audit_and_acceptance||{};
  target.innerHTML=
   '<div class="elia98-output-row"><b>ساختار علمی</b><small>۵ خانواده · معماری ۵×۱۲ · ماتریس ۱۲×۱۲</small><span>ثبت شد</span></div>'+
   families.map(x=>'<div class="elia98-output-row"><b>'+esc(x.family)+'. '+esc(x.name)+'</b><small>'+esc(x.status)+'</small></div>').join('')+
   '<div class="elia98-output-row"><b>شناسه روش‌ها</b><small>METHOD-001 تا METHOD-070 · بدون بازنام‌گذاری</small></div>'+
   '<div class="elia98-output-row"><b>معماری ۱۲×۵</b><small>'+esc(architecture.disciplinary_architecture?.cell_count??60)+' جایگاه در پنج خانواده · '+esc(architecture.disciplinary_architecture?.status||'')+'</small></div>'+
   '<div class="elia98-output-row"><b>ماتریس ۱۲×۱۲</b><small>'+esc(architecture.interaction_matrix?.cell_count??144)+' خانه · '+esc(architecture.interaction_matrix?.status||'')+'</small></div>'+
   Object.entries(methods).map(([id,x])=>'<div class="elia98-output-row"><b>'+esc(id)+'</b><small>'+esc(x.name||x.note||'')+'</small><span>'+esc(x.status)+'</span></div>').join('')+
   methodRows.map(x=>'<div class="elia98-output-row"><b>'+esc(x.method_id)+'</b><small>'+esc(x.historical_name||x.provenance_note||'هویت در انتظار سند اصلی')+'</small><span>'+esc(x.status)+' · '+esc(x.implementation_status)+'</span></div>').join('')+
   blocks.map(x=>'<div class="elia98-output-row"><b>'+esc(x.name)+'</b><small>'+esc((x.scope||[]).join(' · '))+'</small><span>'+esc(x.status)+'</span></div>').join('')+
   '<div class="elia98-output-row"><b>آخرین مرحلهٔ ثبت‌شده</b><small>'+esc(audit.latest_documented_stage||'نامشخص')+' · '+esc((audit.latest_stage_record?.scope||[]).join('؛ '))+'</small><span>'+esc(audit.latest_stage_record?.status||'')+'</span></div>'+
   '<div class="elia98-output-row"><b>وضعیت AUDIT-096 تا 104</b><small>تعریف‌شده؛ اجرای تجربی و پذیرش علمی مستقل لازم است</small><span>'+esc(audit['status_of_AUDIT-096..104']||'')+'</span></div>'+
   '<div class="elia98-output-row"><b>اعتبار تجربی</b><small>آزمون‌های طراحی‌شده: '+esc(audit.test_inventory?.designed_tests??0)+'</small><span>آزمون تجربی تأییدشده: '+esc(audit.test_inventory?.experimentally_validated_tests_recorded??0)+'</span></div>';
 }catch(error){target.innerHTML='<p class="elia98-muted">دفتر پژوهش بارگذاری نشد: '+esc(error.message)+'</p>';}
}
async function refresh(){
 try{
  const response=await fetch('/api/elia98/status',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  $('moduleState').textContent=data.state==='WAIT_DATA'?'داده معتبر در دسترس نیست':(data.state==='SHADOW_RUNNING'?'هشت موتور در حالت پژوهشی آزمایشی فعال‌اند':'داده معتبر در دسترس نیست؛ موتورها منتظر داده‌اند');
  $('engineCount').textContent=String(data.engine_count??8);
  $('outputCount').textContent=String(data.output_count??48);
  $('engineGrid').innerHTML=(data.engines||[]).map(engine=>'<article class="elia98-engine"><div class="elia98-engine-head"><span>'+esc(engine.engine_id)+' · '+esc(engine.name||engine.engine_id)+'</span><span class="elia98-wait">'+esc(engine.mode==='RESEARCH_SHADOW'?'SHADOW فعال':(engine.implementation_status||'NOT_IMPLEMENTED'))+'</span></div><p>مستقل · اجرای پژوهشی روی داده مشترک · بدون معامله</p></article>').join('');
  $('outputTable').innerHTML=(data.outputs||[]).map(item=>'<div class="elia98-output-row"><b>'+esc(item.engine_id)+' · '+esc(item.engine_name||'')+'</b><small>'+esc(item.symbol)+' · '+esc(item.horizon)+' · '+esc(item.reason||'')+'</small><small>DXY: '+esc(item.macro_context?.dxy?.pair_alignment||'UNKNOWN')+' · خبر مهم نزدیک: '+esc(item.macro_context?.news?.high_impact_within_15m??0)+'</small><span class="elia98-wait">'+esc(item.side||'WAIT')+'</span><small>ورود: '+esc(item.entry??'—')+' | حدضرر: '+esc(item.stop_loss??'—')+' | اهداف: '+esc((item.take_profits||[]).join(' / ')||'—')+'</small></div>').join('');
 }catch(error){$('moduleState').textContent='اتصال وضعیت ناموفق';$('engineGrid').innerHTML='<p class="elia98-muted">وضعیت ماژول دریافت نشد؛ هیچ سیگنالی ساخته نشده است. '+esc(error.message)+'</p>';$('outputTable').innerHTML='';}
}
async function refreshForecastLedger(){
 const target=$('forecastLedger');
 if(!target)return;
 try{
  const response=await fetch('/api/elia98/forecasts?limit=30',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  if(!data.count){target.innerHTML='<p class="elia98-muted">هنوز پیش‌بینی‌ای ثبت نشده است.</p>';return;}
  target.innerHTML=(data.items||[]).map(item=>{
   const high=item.forecast?.future_high||{}, low=item.forecast?.future_low||{};
   const hp=high.price_quantiles||{}, lp=low.price_quantiles||{};
   const ht=high.time_to_extreme_bars_quantiles||{}, lt=low.time_to_extreme_bars_quantiles||{};
   const validation=item.result_validation||{};
   const metrics=validation.metrics||{};
   const highMetric=metrics.future_high||{}, lowMetric=metrics.future_low||{};
   const resultHtml=item.outcome
    ? '<small>نتیجه واقعی سقف: '+Number(item.outcome.future_high.price).toFixed(5)+' · خطای قیمت: '+Number(highMetric.absolute_price_error_pips).toFixed(1)+' پیپ · خطای زمان: '+Number(highMetric.absolute_time_error_bars).toFixed(1)+' کندل</small>'+
      '<small>نتیجه واقعی کف: '+Number(item.outcome.future_low.price).toFixed(5)+' · خطای قیمت: '+Number(lowMetric.absolute_price_error_pips).toFixed(1)+' پیپ · خطای زمان: '+Number(lowMetric.absolute_time_error_bars).toFixed(1)+' کندل</small>'+
      '<small>پوشش بازه q05–q95 سقف/کف: '+(highMetric.q05_q95_interval_covered?'بله':'خیر')+' / '+(lowMetric.q05_q95_interval_covered?'بله':'خیر')+' · مهارت پیش‌بینی: هنوز اثبات نشده</small>'
    : '<small>نتیجه آینده هنوز در دفتر ثبت نشده است؛ تا بسته‌شدن ۱۲ کندل آینده امکان اعتبارسنجی وجود ندارد.</small>'+
      '<button type="button" class="elia98-validate-result" data-forecast-id="'+esc(item.forecast_id)+'">بررسی نتیجه پس از بسته‌شدن افق</button>';
   return '<div class="elia98-output-row forecast-row"><b>'+esc(item.forecast_id)+'</b>'+
    '<small>'+esc(new Date(item.issued_at_ms).toLocaleString('fa-IR'))+' · '+esc(item.symbol)+' · '+esc(item.timeframe)+' · '+esc(item.horizon)+'</small>'+
    '<small>سقف آینده q50: '+esc(Number(hp.q50).toFixed(5))+' · زمان میانه: '+esc(ht.q50)+' کندل</small>'+
    '<small>کف آینده q50: '+esc(Number(lp.q50).toFixed(5))+' · زمان میانه: '+esc(lt.q50)+' کندل</small>'+
    '<small>هش داده: '+esc(item.data_sha256)+' · هش مدل: '+esc(item.model_code_sha256)+'</small>'+
    resultHtml+
    '<span class="elia98-wait">ثبت تغییرناپذیر · پژوهشی · غیرقابل معامله</span></div>';
  }).join('');
 }catch(error){target.innerHTML='<p class="elia98-muted">دفتر پیش‌بینی بارگذاری نشد: '+esc(error.message)+'</p>';}
}
async function createFirstSliceForecast(){
 const button=$('createForecast'), message=$('forecastMessage');
 if(!button||button.disabled)return;
 button.disabled=true;button.textContent='در حال محاسبه و ثبت…';
 message.textContent='در حال بررسی داده بسته‌شده EUR/USD در حافظه مشترک…';
 try{
  const response=await fetch('/api/elia98/forecasts/first-slice',{method:'POST',cache:'no-store',headers:{'Accept':'application/json'}});
  const data=await response.json();
  if(!response.ok)throw new Error(data.detail||('HTTP '+response.status));
  const high=data.forecast?.future_high?.price_quantiles||{};
  const low=data.forecast?.future_low?.price_quantiles||{};
  message.textContent='پیش‌بینی ثبت شد · شناسه: '+(data.forecast_record?.forecast_id||'')+
   ' · سقف میانه: '+Number(high.q50).toFixed(5)+' · کف میانه: '+Number(low.q50).toFixed(5)+
   ' · وضعیت: پژوهشی و تأییدنشده';
  await refreshForecastLedger();
 }catch(error){message.textContent='پیش‌بینی ثبت نشد: '+error.message+' · اگر داده کامل یا کندل بسته‌شده در دسترس نباشد، سامانه در حالت انتظار می‌ماند.';}
 finally{button.disabled=false;button.textContent='ثبت یک پیش‌بینی جدید از داده فعلی';}
}
const forecastButton=$('createForecast');
if(forecastButton)forecastButton.addEventListener('click',createFirstSliceForecast);
const forecastLedger=$('forecastLedger');
if(forecastLedger)forecastLedger.addEventListener('click',async event=>{
 const button=event.target.closest('.elia98-validate-result');
 if(!button||button.disabled)return;
 button.disabled=true;button.textContent='در حال بررسی پنجره آینده…';
 try{
  const id=button.getAttribute('data-forecast-id');
  const response=await fetch('/api/elia98/forecasts/'+encodeURIComponent(id)+'/validate',{method:'POST',cache:'no-store',headers:{'Accept':'application/json'}});
  const data=await response.json();
  if(!response.ok)throw new Error(data.detail||('HTTP '+response.status));
  await refreshForecastLedger();
 }catch(error){button.disabled=false;button.textContent='هنوز قابل اعتبارسنجی نیست: '+error.message;}
});
(async()=>{try{await fetch('/api/elia98/market-snapshot',{method:'GET',cache:'no-store'});}catch(_e){}await refresh();await refreshResearchEngines();await refreshResearchLedger();await refreshForecastLedger();})();
})();
