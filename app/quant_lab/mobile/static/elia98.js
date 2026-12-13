(function(){'use strict';
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function refresh(){
 try{
  const response=await fetch('/api/elia98/status',{method:'GET',cache:'no-store',headers:{'Accept':'application/json'}});
  if(!response.ok)throw new Error('HTTP '+response.status);
  const data=await response.json();
  $('moduleState').textContent=data.state==='INTEGRATION_PENDING'?'ماژول مستقل · در حال تکمیل':'وضعیت: '+esc(data.state);
  $('engineCount').textContent=String(data.engine_count??8);
  $('outputCount').textContent=String(data.output_count??48);
  $('engineGrid').innerHTML=(data.engines||[]).map(engine=>'<article class="elia98-engine"><div class="elia98-engine-head"><span>'+esc(engine.engine_id)+'</span><span class="elia98-wait">'+esc(engine.state)+'</span></div><p>الگوریتم متصل نشده · بدون رأی معاملاتی · مستقل از ELIA QUANT</p></article>').join('');
  $('outputTable').innerHTML=(data.outputs||[]).map(item=>'<div class="elia98-output-row"><b>'+esc(item.engine_id)+'</b><small>'+esc(item.symbol)+' · '+esc(item.horizon)+'</small><span class="elia98-wait">WAIT</span></div>').join('');
 }catch(error){$('moduleState').textContent='اتصال وضعیت ناموفق';$('engineGrid').innerHTML='<p class="elia98-muted">وضعیت ماژول دریافت نشد؛ هیچ سیگنالی ساخته نشده است. '+esc(error.message)+'</p>';$('outputTable').innerHTML='';}
}
refresh();
})();
