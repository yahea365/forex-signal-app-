// ELIA98 runtime parse repair: verified with node --check in CI.
(function(){'use strict';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function fetchJson(path,timeoutMs=12000){
 const controller=new AbortController();
 const timer=setTimeout(()=>controller.abort(),timeoutMs);
 try{
  const response=await fetch(path,{method:'GET',cache:'no-store',headers:{'Accept':'application/json'},signal:controller.signal});
  const payload=await response.json().catch(()=>({detail:'پاسخ JSON معتبر نیست.'}));
  if(!response.ok){const detail=payload.detail;throw new Error(typeof detail==='string'?detail:JSON.stringify(detail||('HTTP '+response.status)));}
  return payload;
 }catch(error){
  if(error&&error.name==='AbortError')throw new Error('مهلت پاسخ API پس از '+Math.round(timeoutMs/1000)+' ثانیه تمام شد.');
  throw error;
 }finally{clearTimeout(timer);}
}
function priceCell(label,value,kind){return '<div class="price-cell '+kind+'"><small>'+label+'</small><strong>'+esc(value??'—')+'</strong></div>';}
function renderOutput(item){
 const symbol=String(item.symbol||'').toUpperCase();
 const pairClass=symbol==='EURUSD'?'eurusd':(symbol==='GBPUSD'?'gbpusd':'');
 const pairLabel=symbol==='EURUSD'?'EUR/USD':(symbol==='GBPUSD'?'GBP/USD':symbol);
 const side=String(item.side||'WAIT').toUpperCase();
 const sideClass=side==='BUY'?'buy':(side==='SELL'?'sell':'wait');
 const targets=Array.isArray(item.take_profits)?item.take_profits:[];
 const prices=side==='WAIT'
  ? '<div class="price-grid">'+priceCell('قیمت ورود','—','entry')+priceCell('حد ضرر (SL)','—','stop')+priceCell('هدف ۱ (TP1)','—','target')+priceCell('هدف ۲ (TP2)','—','target')+priceCell('هدف ۳ (TP3)','—','target')+'</div>'
  : '<div class="price-grid">'+priceCell('قیمت ورود',item.entry,'entry')+priceCell('حد ضرر (SL)',item.stop_loss,'stop')+priceCell('هدف ۱ (TP1)',targets[0],'target')+priceCell('هدف ۲ (TP2)',targets[1],'target')+priceCell('هدف ۳ (TP3)',targets[2],'target')+'</div>';
 const reason=item.reason?'<div class="reason">'+esc(item.reason)+'</div>':'';
 const macro='<small>DXY: '+esc(item.macro_context?.dxy?.pair_alignment||'UNKNOWN')+' · خبر مهم نزدیک: '+esc(item.macro_context?.news?.high_impact_within_15m??0)+'</small>';
 return '<article class="elia98-output-row signal-'+sideClass+'"><div class="signal-identity"><div class="pair-name '+pairClass+'">'+esc(pairLabel)+' · '+esc(item.horizon||'')+'</div><small>'+esc(item.engine_id)+' · '+esc(item.engine_name||'')+'</small></div><span class="signal-side '+sideClass+'">'+(side==='BUY'?'▲ ':side==='SELL'?'▼ ':'')+esc(side)+'</span>'+macro+prices+reason+'</article>';
}
async function refreshResearchLedger(){
 const target=$('researchLedger');if(!target)return;
 try{
  const manifest=await fetchJson('/api/elia98/research-manifest',15000);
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
  const data=await fetchJson('/api/elia98/status',15000);
  $('moduleState').textContent=data.state==='WAIT_DATA'?'داده معتبر در دسترس نیست':(data.state==='SHADOW_RUNNING'?'هشت موتور در حالت پژوهشی آزمایشی فعال‌اند':'وضعیت پژوهش: '+esc(data.state||'نامشخص'));
  $('engineCount').textContent=String(data.engine_count??8);
  $('outputCount').textContent=String(data.output_count??48);
  const market=data.market_data||{},validation=market.validation||{};
  const pairs=validation.pairs||{};
  const pairDetails=Object.entries(pairs).map(([pair,item])=>{
   const counts=Object.entries(item.frame_counts||{}).map(([frame,count])=>frame+': '+count+'/60').join(' · ');
   const missing=item.missing_or_short_frames||[];
   return pair+' — Quote: '+(item.quote_state||'نامشخص')+' — '+counts+(missing.length?' — کمبود: '+missing.join(', '):'');
  }).join(' | ');
  const quotes=Object.values(market.quotes||{});
  const candleGroups=Object.values(market.candles||{});
  const candleStates=candleGroups.flatMap(group=>Object.values(group||{}));
  const freshQuotes=quotes.filter(q=>q&&q.state==='FRESH').length;
  const readyCandles=candleStates.filter(c=>c&&c.state==='READY').length;
  $('marketDataState').innerHTML='<strong>داده مشترک ELIA QUANT:</strong> '+esc(market.state||'نامشخص')+
   ' · اعتبار snapshot: '+(data.data_valid?'تأییدشده':'تأییدنشده')+
   (pairDetails?' · '+esc(pairDetails):' · قیمت‌های تازه: '+freshQuotes+'/2 · تایم‌فریم‌های آماده: '+readyCandles+'/10')+
   (market.reason?' · علت: '+esc(market.reason):'')+
   (market.snapshot_id?' · شناسه: '+esc(market.snapshot_id):'')+
   (data.data_valid?'':' · تا تکمیل دادهٔ معتبر، خروجی‌ها WAIT می‌مانند.');
  $('engineGrid').innerHTML=(data.engines||[]).map(engine=>'<article class="elia98-engine"><div class="elia98-engine-head"><span>'+esc(engine.engine_id)+' · '+esc(engine.name||engine.engine_id)+'</span><span class="elia98-wait">'+esc(engine.mode==='RESEARCH_SHADOW'?'SHADOW فعال':(engine.implementation_status||'NOT_IMPLEMENTED'))+'</span></div><p>مستقل · اجرای پژوهشی روی داده مشترک · بدون معامله</p></article>').join('');
  $('outputTable').innerHTML=(data.outputs||[]).map(renderOutput).join('');
 }catch(error){$('moduleState').textContent='اتصال وضعیت ناموفق';$('marketDataState').textContent='دریافت وضعیت بازار ناموفق بود: '+error.message;$('engineGrid').innerHTML='<p class="elia98-muted">وضعیت ماژول دریافت نشد؛ هیچ سیگنالی ساخته نشده است. '+esc(error.message)+'</p>';$('outputTable').innerHTML='';}
}
const refreshButton=$('refreshElia98');
if(refreshButton)refreshButton.addEventListener('click',async()=>{refreshButton.disabled=true;refreshButton.textContent='در حال دریافت…';await refresh();await refreshResearchLedger();refreshButton.disabled=false;refreshButton.textContent='به‌روزرسانی';});
(async()=>{await refresh();await refreshResearchLedger();})();
setInterval(refresh,30000);
setInterval(refreshResearchLedger,300000);
})();