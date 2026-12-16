(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const SIZE_KEY = 'elia98_signal_card_size_v1';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
  const fmt = value => Number.isFinite(Number(value)) ? Number(value).toFixed(5) : '—';
  function apiBase() {
    const value = String((window.FX_RUNTIME_CONFIG || {}).apiBaseUrl || '').trim();
    return value.replace(/\/+$/, '');
  }
  async function getJson(path) {
    const response = await fetch(apiBase() + path, {
      method: 'GET', cache: 'no-store', headers: { Accept: 'application/json' }
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || ('HTTP ' + response.status));
    return data;
  }
  function setCardSize(value) {
    const root = $('elia98Root');
    root.classList.remove('elia98-size-small', 'elia98-size-medium', 'elia98-size-large');
    root.classList.add('elia98-size-' + (value || 'medium'));
    try { localStorage.setItem(SIZE_KEY, value || 'medium'); } catch (_) {}
  }
  function loadCardSize() {
    let value = 'medium';
    try { value = localStorage.getItem(SIZE_KEY) || 'medium'; } catch (_) {}
    const control = $('elia98CardSize');
    control.value = value;
    setCardSize(value);
    control.addEventListener('change', () => setCardSize(control.value));
  }
  function renderSignalCard(item) {
    const side = String(item.side || item.status || 'WAIT').toUpperCase();
    const sideClass = side === 'BUY' ? 'elia98-buy' : side === 'SELL' ? 'elia98-sell' : 'elia98-wait';
    const symbol = String(item.symbol || 'نماد نامشخص').replace(/([A-Z]{3})([A-Z]{3})/, '$1/$2');
    const targets = Array.isArray(item.take_profits) ? item.take_profits : [];
    const targetHtml = targets.length
      ? targets.map((value, index) => '<span class="elia98-price-target"><small>هدف ' + (index + 1) + '</small><b>' + esc(fmt(value)) + '</b></span>').join('')
      : '<span class="elia98-price-target"><small>هدف</small><b>—</b></span>';
    const detail = [item.engine_id, item.engine_name, item.horizon].filter(Boolean).join(' · ');
    const confidence = item.confidence == null ? '—' : (Number(item.confidence) * 100).toFixed(1) + '%';
    return '<article class="elia98-signal-card">' +
      '<div class="elia98-signal-top"><div><div class="elia98-signal-symbol">' + esc(symbol) + '</div><small>' + esc(detail) + '</small></div>' +
      '<strong class="elia98-signal-side ' + sideClass + '">' + esc(side) + '</strong></div>' +
      '<div class="elia98-signal-prices"><div class="elia98-price-entry"><small>ورود</small><b>' + esc(fmt(item.entry)) + '</b></div>' +
      '<div class="elia98-price-stop"><small>حد ضرر</small><b>' + esc(fmt(item.stop_loss)) + '</b></div>' +
      '<div class="elia98-price-targets">' + targetHtml + '</div></div>' +
      '<div class="elia98-signal-foot"><span>وضعیت: ' + esc(item.implementation_status || 'RESEARCH_ONLY') + '</span>' +
      '<span>امتیاز غیرکالیبره: ' + esc(confidence) + '</span><span>' + esc(item.reason || '') + '</span></div>' +
      '<div class="elia98-signal-disclaimer">پژوهشی · اعتبارسنجی‌نشده · بدون اجرای سفارش</div></article>';
  }
  async function refreshStatus() {
    const data = await getJson('/api/elia98/status');
    $('moduleState').textContent = data.state === 'WAIT_DATA'
      ? 'منتظر داده معتبر بازار'
      : 'موتورهای پژوهشی در حالت SHADOW';
    $('engineCount').textContent = String(data.engine_count ?? 8);
    $('outputCount').textContent = String(data.output_count ?? 48);
    $('engineGrid').innerHTML = (data.engines || []).map(engine =>
      '<article class="elia98-engine"><div class="elia98-engine-head"><span>' +
      esc(engine.engine_id) + ' · ' + esc(engine.name || '') + '</span><span class="elia98-wait">' +
      esc(engine.mode || engine.implementation_status || 'RESEARCH_ONLY') +
      '</span></div><p>مستقل · فقط‌خواندنی · بدون معامله</p></article>'
    ).join('') || '<p class="elia98-muted">موتوری ثبت نشده است.</p>';
    $('outputTable').innerHTML = (data.outputs || []).map(renderSignalCard).join('') ||
      '<p class="elia98-muted">خروجی پژوهشی موجود نیست.</p>';
  }
  async function refreshResearchLedger() {
    const target = $('researchLedger');
    try {
      const [manifest, architecture] = await Promise.all([
        getJson('/api/elia98/research-manifest'),
        getJson('/api/elia98/research-architecture')
      ]);
      const families = manifest.scientific_families || [];
      const identity = manifest.method_identity_ledger || {};
      const methods = architecture.methods || [];
      const blocks = manifest.additional_research_blocks || [];
      const audit = manifest.audit_and_acceptance || {};
      const disciplinary = architecture.disciplinary_architecture || {};
      const matrix = architecture.interaction_matrix || {};
      target.innerHTML =
        '<div class="elia98-output-row"><b>چارچوب علمی</b><small>۵ خانواده · ۵×۱۲ = ' +
        esc(disciplinary.cell_count ?? 60) + ' جایگاه · ماتریس ۱۲×۱۲ = ' +
        esc(matrix.cell_count ?? 144) + ' خانه</small></div>' +
        families.map(item => '<div class="elia98-output-row"><b>' + esc(item.family) + '. ' +
          esc(item.name) + '</b><small>' + esc(item.status) + '</small></div>').join('') +
        '<div class="elia98-output-row"><b>دفتر هویت تاریخی METHOD-001 تا 070</b>' +
        '<small>نام‌های بازیابی‌نشده، از جمله 008 تا 012، حدس زده نمی‌شوند.</small></div>' +
        Object.entries(identity).map(([id, item]) => '<div class="elia98-output-row"><b>' +
          esc(id) + '</b><small>' + esc(item.note || item.name || '') + '</small><span>' +
          esc(item.status) + '</span></div>').join('') +
        methods.map(item => '<div class="elia98-output-row"><b>' + esc(item.method_id) +
          '</b><small>' + esc(item.historical_name || item.research_label || item.provenance_note || 'هویت حل‌نشده') +
          '</small><span>' + esc(item.status) + ' · ' + esc(item.implementation_status) +
          ' · ' + esc(item.empirical_status) + '</span></div>').join('') +
        blocks.map(item => '<div class="elia98-output-row"><b>' + esc(item.name) +
          '</b><small>' + esc((item.scope || []).join(' · ')) + '</small><span>' +
          esc(item.status) + '</span></div>').join('') +
        '<div class="elia98-output-row"><b>آخرین مرحله ثبت‌شده</b><small>' +
        esc(audit.latest_documented_stage || 'نامشخص') + ' · ' +
        esc((audit.latest_stage_record?.scope || []).join('؛ ')) + '</small><span>' +
        esc(audit.latest_stage_record?.status || '') + '</span></div>' +
        '<div class="elia98-output-row"><b>اعتبار تجربی</b><small>آزمون‌های طراحی‌شده: ' +
        esc(audit.test_inventory?.designed_tests ?? 0) + '</small><span>تأیید تجربی ثبت‌شده: ' +
        esc(audit.test_inventory?.experimentally_validated_tests_recorded ?? 0) +
        ' · ' + esc(audit.test_inventory?.overall_empirical_status || 'NOT_VALIDATED') +
        '</span></div>';
    } catch (error) {
      target.innerHTML = '<p class="elia98-muted">دفتر پژوهش بارگذاری نشد: ' + esc(error.message) + '</p>';
    }
  }
  async function start() {
    loadCardSize();
    try { await getJson('/api/elia98/market-snapshot'); } catch (_) {}
    try {
      await refreshStatus();
    } catch (error) {
      $('moduleState').textContent = 'اتصال وضعیت ناموفق';
      $('engineGrid').innerHTML = '<p class="elia98-muted">وضعیت ماژول دریافت نشد: ' + esc(error.message) + '</p>';
      $('outputTable').innerHTML = '';
    }
    await refreshResearchLedger();
  }
  start();
})();