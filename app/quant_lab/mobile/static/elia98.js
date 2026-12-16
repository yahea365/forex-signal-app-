(function(){'use strict';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=value=>Number.isFinite(Number(value))?Number(value).toFixed(5):'—';
const SIZE_KEY='elia98_signal_card_size_v1';
const apiBase=()=>{const value=String((window.FX_RUNTIME_CONFIG||{}).apiBaseUrl||'');return value.endsWith('/')?value.slice(0,-1):value;};
function setCardSize(value){const root=$('elia98Root');root.classList.remove('elia98-size-small','elia98-size-medium','elia98-size-large');root.classList.add('elia98-size-'+(value||'medium'));try{localStorage.setItem(SIZE_KEY,value||'medium');}catch(_){}}
function loadCardSize(){let value='medium';try{value=localStorage.getItem(SIZE_KEY)||'medium';}catch(_){}const control=$('elia98CardSize');if(control){control.value=value;setCardSize(value);control.addEventListener('change',()=>setCardSize(control.value));}}
function renderSignalCard(item){
 const side=String(item.side||'WAIT').toUpperCase(),sideClass=side==='BUY'?'elia98-buy':side==='SELL'?'elia98-sell':'elia98-wait';
 const symbol=String(item.symbol||'نماد نامشخص').replace(/([A-Z]{3})([A-Z]{3})/,'$1/$2');
 const targets=Array.isArray(item.take_profits)?item.take_profits:(item.take_profit!=null?[item.take_profit]:[]);
 const targetHtml=targets.length?targets.map((v,i)=>'<span class="elia98-price-target"><small>هدف '+(i+1)+'</small><b>'+esc(fmt(v))+'</b></span>').join(''):'<span class="elia98-price-target"><small>هدف</small><b>—</b></span>';
 const detail=[item.engine_id,item.engine_name,item.horizon,item.timeframe].filter(Boolean).join(' · ');
 return '<article class="elia98-signal-card"><div class="elia98-signal-top"><div><div class="elia98-signal-symbol">'+esc(symbol)+'</div><small>'+esc(detail)+'</small></div><strong class="elia98-signal-side '+sideClass+'">'+esc(side)+'</strong></div><div class="elia98-signal-prices"><div class="elia98-price-entry"><small>ورود</small><b>'+esc(fmt(item.entry))+'</b></div><div class="elia98-price-stop"><small>حد ضرر</small><b>'+esc(fmt(item.stop_loss??item.sl))+'</b></div><div class="elia98-price-targets">'+targetHtml+'</div></div><div class="elia98-signal-foot"><span>'+esc(item.state||item.status||'RESEARCH_ONLY')+'</span><span>'+esc(item.reason||'')+'</span><span>'+esc(item.signal_time||item.time||'')+'</span></div><div class="elia98-signal-disclaimer">پژوهشی · اعتبارسنجی‌نشده · بدون اجرای سفارش</div></article>';
}
async function refreshResearchEngines(){
 const target=$('engineGrid');if(!target)return;
 try{
  const response=await fetch(apiBase()+'/api/elia98/research-engines',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  const labels={E1:'دینامیک قیمت',E2:'ساختار موج',E3:'موجک',E4:'نقاط چرخش',E5:'رژیم و چرخه',E6:'تحلیل آماری',E7:'زمینه بین‌بازاری',E8:'عدم‌قطعیت'};
  target.innerHTML=(data.outputs||[]).map(item=>{
   const detail=item.metrics||item.wave_state||item.wavelet||(item.turning_risk?{risk:item.turning_risk,candidates:item.turning_point_candidates}:null)||item.regime||item.cross_market||item.uncertainty_diagnostics||{};
   return '<div class="elia98-engine"><div class="elia98-engine-head"><span>'+esc(item.engine_id)+' · '+esc(labels[item.engine_id]||item.engine_name||'')+'</span><span class="elia98-wait">'+esc(item.state||'RESEARCH')+'</span></div><p>'+esc(item.symbol)+' · '+esc(item.horizon)+' · '+esc(item.timeframe)+'</p><small>'+esc(JSON.stringify(detail))+'</small><p>RESEARCH ONLY · NOT VALIDATED</p></div>';
  }).join('')||'<p class="elia98-muted">خروجی پژوهشی موجود نیست.</p>';
 }catch(error){target.innerHTML='<p class="elia98-muted">موتورهای پژوهشی بارگذاری نشدند: '+esc(error.message)+'</p>';}
}
async function refreshResearchLedger(){
 const target=$('researchLedger');if(!target)return;
 try{
  const [manifestResponse,architectureResponse]=await Promise.all([
   fetch(apiBase()+'/api/elia98/research-manifest',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}}),
   fetch(apiBase()+'/api/elia98/research-architecture',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}})
  ]);
  if(!manifestResponse.ok)throw new Error('research-manifest HTTP '+manifestResponse.status);
  if(!architectureResponse.ok)throw new Error('research-architecture HTTP '+architectureResponse.status);
  const manifest=await manifestResponse.json(),architecture=await architectureResponse.json();
  const families=manifest.scientific_families||[],methods=manifest.method_identity_ledger||{},methodRows=architecture.methods||[],blocks=manifest.additional_research_blocks||[],audit=manifest.audit_and_acceptance||{},disciplinary=architecture.disciplinary_architecture||{},matrix=architecture.interaction_matrix||{};
  target.innerHTML='<div class="elia98-output-row"><b>ساختار علمی</b><small>۵ خانواده · معماری ۵×۱۲ · ماتریس ۱۲×۱۲</small><span>ثبت‌شده</span></div>'+families.map(x=>'<div class="elia98-output-row"><b>'+esc(x.family)+'. '+esc(x.name)+'</b><small>'+esc(x.status)+'</small></div>').join('')+'<div class="elia98-output-row"><b>دفتر هویت تاریخی روش‌ها</b><small>METHOD-001 تا METHOD-070 · هویت‌های نامعلوم بدون حدس باقی می‌مانند.</small></div>'+Object.entries(methods).map(([id,x])=>'<div class="elia98-output-row"><b>'+esc(id)+'</b><small>'+esc(x.name||x.note||'')+'</small><span>'+esc(x.status)+'</span></div>').join('')+'<div class="elia98-output-row"><b>معماری ۵×۱۲</b><small>'+esc(disciplinary.cell_count??60)+' جایگاه · '+esc(disciplinary.status||'')+'</small></div>'+'<div class="elia98-output-row"><b>ماتریس ۱۲×۱۲</b><small>'+esc(matrix.cell_count??144)+' خانه · '+esc(matrix.status||'')+'</small></div>'+methodRows.map(x=>'<div class="elia98-output-row"><b>'+esc(x.method_id)+'</b><small>'+esc(x.historical_name||x.research_label||x.provenance_note||'هویت تاریخی حل‌نشده')+'</small><span>'+esc(x.status)+' · '+esc(x.implementation_status)+' · '+esc(x.empirical_status)+'</span></div>').join('')+blocks.map(x=>'<div class="elia98-output-row"><b>'+esc(x.name)+'</b><small>'+esc((x.scope||[]).join(' · '))+'</small><span>'+esc(x.status)+'</span></div>').join('')+'<div class="elia98-output-row"><b>آخرین مرحلهٔ ثبت‌شده</b><small>'+esc(audit.latest_documented_stage||'نامشخص')+' · '+esc((audit.latest_stage_record?.scope||[]).join('؛ '))+'</small><span>'+esc(audit.latest_stage_record?.status||'')+'</span></div>'+'<div class="elia98-output-row"><b>وضعیت AUDIT-096 تا 104</b><small>تعریف‌شده؛ اجرای تجربی و پذیرش علمی مستقل لازم است</small><span>'+esc(audit['status_of_AUDIT-096..104']||'')+'</span></div>'+'<div class="elia98-output-row"><b>اعتبار تجربی</b><small>آزمون‌های طراحی‌شده: '+esc(audit.test_inventory?.designed_tests??0)+'</small><span>آزمون تجربی تأییدشده: '+esc(audit.test_inventory?.experimentally_validated_tests_recorded??0)+'</span></div>';
 }catch(error){target.innerHTML='<p class="elia98-muted">دفتر پژوهش بارگذاری نشد: '+esc(error.message)+'</p>';}
}
async function refresh(){
 try{
  const response=await fetch(apiBase()+'/api/elia98/status',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  $('moduleState').textContent=data.state==='WAIT_DATA'?'داده معتبر در دسترس نیست':(data.state==='SHADOW_RUNNING'?'هشت موتور در حالت پژوهشی آزمایشی فعال‌اند':'داده معتبر در دسترس نیست؛ موتورها منتظر داده‌اند');
  $('engineCount').textContent=String(data.engine_count??8);$('outputCount').textContent=String(data.output_count??48);
  $('engineGrid').innerHTML=(data.engines||[]).map(engine=>'<article class="elia98-engine"><div class="elia98-engine-head"><span>'+esc(engine.engine_id)+' · '+esc(engine.name||engine.engine_id)+'</span><span class="elia98-wait">'+esc(engine.mode==='RESEARCH_SHADOW'?'SHADOW فعال':(engine.implementation_status||'NOT_IMPLEMENTED'))+'</span></div><p>مستقل · اجرای پژوهشی روی داده مشترک · بدون معامله</p></article>').join('');
  $('outputTable').innerHTML=(data.outputs||[]).map(renderSignalCard).join('')||'<p class="elia98-muted">خروجی پژوهشی موجود نیست.</p>';
 }catch(error){$('moduleState').textContent='اتصال وضعیت ناموفق';$('engineGrid').innerHTML='<p class="elia98-muted">وضعیت ماژول دریافت نشد؛ هیچ سیگنالی ساخته نشده است. '+esc(error.message)+'</p>';$('outputTable').innerHTML='';}
}
loadCardSize();
(async()=>{try{await fetch(apiBase()+'/api/elia98/market-snapshot',{method:'GET',cache:'no-store'});}catch(_e){}await refresh();await refreshResearchLedger();})();
})();),'');
function setCardSize(value){const root=$('elia98Root');root.classList.remove('elia98-size-small','elia98-size-medium','elia98-size-large');root.classList.add('elia98-size-'+(value||'medium'));try{localStorage.setItem(SIZE_KEY,value||'medium');}catch(_){}}
function loadCardSize(){let value='medium';try{value=localStorage.getItem(SIZE_KEY)||'medium';}catch(_){}const control=$('elia98CardSize');if(control){control.value=value;setCardSize(value);control.addEventListener('change',()=>setCardSize(control.value));}}
function renderSignalCard(item){
 const side=String(item.side||'WAIT').toUpperCase(),sideClass=side==='BUY'?'elia98-buy':side==='SELL'?'elia98-sell':'elia98-wait';
 const symbol=String(item.symbol||'نماد نامشخص').replace(/([A-Z]{3})([A-Z]{3})/,'$1/$2');
 const targets=Array.isArray(item.take_profits)?item.take_profits:(item.take_profit!=null?[item.take_profit]:[]);
 const targetHtml=targets.length?targets.map((v,i)=>'<span class="elia98-price-target"><small>هدف '+(i+1)+'</small><b>'+esc(fmt(v))+'</b></span>').join(''):'<span class="elia98-price-target"><small>هدف</small><b>—</b></span>';
 const detail=[item.engine_id,item.engine_name,item.horizon,item.timeframe].filter(Boolean).join(' · ');
 return '<article class="elia98-signal-card"><div class="elia98-signal-top"><div><div class="elia98-signal-symbol">'+esc(symbol)+'</div><small>'+esc(detail)+'</small></div><strong class="elia98-signal-side '+sideClass+'">'+esc(side)+'</strong></div><div class="elia98-signal-prices"><div class="elia98-price-entry"><small>ورود</small><b>'+esc(fmt(item.entry))+'</b></div><div class="elia98-price-stop"><small>حد ضرر</small><b>'+esc(fmt(item.stop_loss??item.sl))+'</b></div><div class="elia98-price-targets">'+targetHtml+'</div></div><div class="elia98-signal-foot"><span>'+esc(item.state||item.status||'RESEARCH_ONLY')+'</span><span>'+esc(item.reason||'')+'</span><span>'+esc(item.signal_time||item.time||'')+'</span></div><div class="elia98-signal-disclaimer">پژوهشی · اعتبارسنجی‌نشده · بدون اجرای سفارش</div></article>';
}
async function refreshResearchEngines(){
 const target=$('engineGrid');if(!target)return;
 try{
  const response=await fetch(apiBase()+'/api/elia98/research-engines',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  const labels={E1:'دینامیک قیمت',E2:'ساختار موج',E3:'موجک',E4:'نقاط چرخش',E5:'رژیم و چرخه',E6:'تحلیل آماری',E7:'زمینه بین‌بازاری',E8:'عدم‌قطعیت'};
  target.innerHTML=(data.outputs||[]).map(item=>{
   const detail=item.metrics||item.wave_state||item.wavelet||(item.turning_risk?{risk:item.turning_risk,candidates:item.turning_point_candidates}:null)||item.regime||item.cross_market||item.uncertainty_diagnostics||{};
   return '<div class="elia98-engine"><div class="elia98-engine-head"><span>'+esc(item.engine_id)+' · '+esc(labels[item.engine_id]||item.engine_name||'')+'</span><span class="elia98-wait">'+esc(item.state||'RESEARCH')+'</span></div><p>'+esc(item.symbol)+' · '+esc(item.horizon)+' · '+esc(item.timeframe)+'</p><small>'+esc(JSON.stringify(detail))+'</small><p>RESEARCH ONLY · NOT VALIDATED</p></div>';
  }).join('')||'<p class="elia98-muted">خروجی پژوهشی موجود نیست.</p>';
 }catch(error){target.innerHTML='<p class="elia98-muted">موتورهای پژوهشی بارگذاری نشدند: '+esc(error.message)+'</p>';}
}
async function refreshResearchLedger(){
 const target=$('researchLedger');if(!target)return;
 try{
  const response=await fetch(apiBase()+'/api/elia98/research-manifest',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const manifest=await response.json(),families=manifest.scientific_families||[],methods=manifest.method_identity_ledger||{},architecture=manifest.research_architecture||{},methodRows=architecture.methods||[],blocks=manifest.additional_research_blocks||[],audit=manifest.audit_and_acceptance||{};
  target.innerHTML='<div class="elia98-output-row"><b>ساختار علمی</b><small>۵ خانواده · معماری ۵×۱۲ · ماتریس ۱۲×۱۲</small><span>ثبت شد</span></div>'+families.map(x=>'<div class="elia98-output-row"><b>'+esc(x.family)+'. '+esc(x.name)+'</b><small>'+esc(x.status)+'</small></div>').join('')+'<div class="elia98-output-row"><b>شناسه روش‌ها</b><small>METHOD-001 تا METHOD-070 · بدون بازنام‌گذاری</small></div>'+'<div class="elia98-output-row"><b>معماری ۱۲×۵</b><small>'+esc(architecture.disciplinary_architecture?.cell_count??60)+' جایگاه در پنج خانواده · '+esc(architecture.disciplinary_architecture?.status||'')+'</small></div>'+'<div class="elia98-output-row"><b>ماتریس ۱۲×۱۲</b><small>'+esc(architecture.interaction_matrix?.cell_count??144)+' خانه · '+esc(architecture.interaction_matrix?.status||'')+'</small></div>'+Object.entries(methods).map(([id,x])=>'<div class="elia98-output-row"><b>'+esc(id)+'</b><small>'+esc(x.name||x.note||'')+'</small><span>'+esc(x.status)+'</span></div>').join('')+methodRows.map(x=>'<div class="elia98-output-row"><b>'+esc(x.method_id)+'</b><small>'+esc(x.historical_name||x.provenance_note||'هویت در انتظار سند اصلی')+'</small><span>'+esc(x.status)+' · '+esc(x.implementation_status)+'</span></div>').join('')+blocks.map(x=>'<div class="elia98-output-row"><b>'+esc(x.name)+'</b><small>'+esc((x.scope||[]).join(' · '))+'</small><span>'+esc(x.status)+'</span></div>').join('')+'<div class="elia98-output-row"><b>آخرین مرحلهٔ ثبت‌شده</b><small>'+esc(audit.latest_documented_stage||'نامشخص')+' · '+esc((audit.latest_stage_record?.scope||[]).join('؛ '))+'</small><span>'+esc(audit.latest_stage_record?.status||'')+'</span></div>'+'<div class="elia98-output-row"><b>وضعیت AUDIT-096 تا 104</b><small>تعریف‌شده؛ اجرای تجربی و پذیرش علمی مستقل لازم است</small><span>'+esc(audit['status_of_AUDIT-096..104']||'')+'</span></div>'+'<div class="elia98-output-row"><b>اعتبار تجربی</b><small>آزمون‌های طراحی‌شده: '+esc(audit.test_inventory?.designed_tests??0)+'</small><span>آزمون تجربی تأییدشده: '+esc(audit.test_inventory?.experimentally_validated_tests_recorded??0)+'</span></div>';
 }catch(error){target.innerHTML='<p class="elia98-muted">دفتر پژوهش بارگذاری نشد: '+esc(error.message)+'</p>';}
}
async function refresh(){
 try{
  const response=await fetch(apiBase()+'/api/elia98/status',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  $('moduleState').textContent=data.state==='WAIT_DATA'?'داده معتبر در دسترس نیست':(data.state==='SHADOW_RUNNING'?'هشت موتور در حالت پژوهشی آزمایشی فعال‌اند':'داده معتبر در دسترس نیست؛ موتورها منتظر داده‌اند');
  $('engineCount').textContent=String(data.engine_count??8);$('outputCount').textContent=String(data.output_count??48);
  $('engineGrid').innerHTML=(data.engines||[]).map(engine=>'<article class="elia98-engine"><div class="elia98-engine-head"><span>'+esc(engine.engine_id)+' · '+esc(engine.name||engine.engine_id)+'</span><span class="elia98-wait">'+esc(engine.mode==='RESEARCH_SHADOW'?'SHADOW فعال':(engine.implementation_status||'NOT_IMPLEMENTED'))+'</span></div><p>مستقل · اجرای پژوهشی روی داده مشترک · بدون معامله</p></article>').join('');
  $('outputTable').innerHTML=(data.outputs||[]).map(renderSignalCard).join('')||'<p class="elia98-muted">خروجی پژوهشی موجود نیست.</p>';
 }catch(error){$('moduleState').textContent='اتصال وضعیت ناموفق';$('engineGrid').innerHTML='<p class="elia98-muted">وضعیت ماژول دریافت نشد؛ هیچ سیگنالی ساخته نشده است. '+esc(error.message)+'</p>';$('outputTable').innerHTML='';}
}
loadCardSize();
(async()=>{try{await fetch(apiBase()+'/api/elia98/market-snapshot',{method:'GET',cache:'no-store'});}catch(_e){}await refresh();await refreshResearchLedger();})();
})();