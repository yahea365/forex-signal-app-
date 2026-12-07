/* Public runtime settings only. Never place Do not put credentials in this public file. */
(function (root) {
  'use strict';
  root.FX_RUNTIME_CONFIG = Object.freeze({
    // Empty keeps the hosted PWA on its own origin. Native builds must set an HTTPS API origin.
    apiBaseUrl: ''
  });
})(typeof window !== 'undefined' ? window : globalThis);


/* Candle chart runtime.
 * The HTML's original inline chart block shared a script tag with src=runtime-config.js.
 * Browsers ignore inline content in a script tag that has src, so keep chart behavior
 * in this real external asset. No market data or credentials are embedded here.
 */
(function (root) {
  'use strict';
  const byId = id => root.document && root.document.getElementById(id);
  const palette = { up: '#38c98b', down: '#ff6b76', grid: '#26364d', text: '#9fb0c6' };

  function drawCandles(rows) {
    const svg = byId('candleChart');
    if (!svg) return;
    if (!Array.isArray(rows) || rows.length < 2) {
      svg.innerHTML = '<text x="450" y="170" fill="#9fb0c6" text-anchor="middle" font-size="16">کندل معتبر کافی نیست</text>';
      return;
    }
    const valid = rows.every(c => {
      const o = Number(c.open), h = Number(c.high), l = Number(c.low), close = Number(c.close), ts = Number(c.ts);
      return [o, h, l, close, ts].every(Number.isFinite) &&
        h >= Math.max(o, close, l) && l <= Math.min(o, close, h);
    });
    if (!valid) {
      svg.innerHTML = '<text x="450" y="170" fill="#ff6b76" text-anchor="middle" font-size="15">ساختار کندل دریافتی معتبر نیست</text>';
      return;
    }
    const W = 900, H = 340, L = 18, R = 82, T = 18, B = 34;
    const plotW = W - L - R, plotH = H - T - B;
    const vals = rows.flatMap(c => [Number(c.high), Number(c.low)]);
    let min = Math.min(...vals), max = Math.max(...vals);
    if (max <= min) { max = min + 0.0001; }
    const pad = (max - min) * 0.08; min -= pad; max += pad;
    const y = value => T + (max - value) / (max - min) * plotH;
    const step = plotW / rows.length, bodyW = Math.max(2, Math.min(9, step * 0.62));
    let out = '';
    for (let k = 0; k <= 4; k++) {
      const value = max - (max - min) * k / 4, yy = T + plotH * k / 4;
      out += '<line x1="' + L + '" y1="' + yy + '" x2="' + (W-R) + '" y2="' + yy + '" stroke="' + palette.grid + '"/>';
      out += '<text x="' + (W-8) + '" y="' + (yy+4) + '" fill="' + palette.text + '" font-size="11" text-anchor="end">' + value.toFixed(5) + '</text>';
    }
    rows.forEach((c, i) => {
      const x = L + step * (i + 0.5), o = Number(c.open), close = Number(c.close);
      const hi = Number(c.high), lo = Number(c.low), up = close >= o;
      const color = up ? palette.up : palette.down;
      const top = y(Math.max(o, close)), bottom = y(Math.min(o, close));
      const title = new Date(Number(c.ts)).toLocaleString('fa-IR') +
        ' | O ' + o + ' H ' + hi + ' L ' + lo + ' C ' + close;
      out += '<line x1="' + x + '" y1="' + y(hi) + '" x2="' + x + '" y2="' + y(lo) + '" stroke="' + color + '" stroke-width="1.5"/>';
      out += '<rect x="' + (x-bodyW/2) + '" y="' + top + '" width="' + bodyW + '" height="' + Math.max(1,bottom-top) + '" fill="' + color + '" rx="1"><title>' + title + '</title></rect>';
    });
    for (let k = 0; k < 5; k++) {
      const idx = Math.min(rows.length-1, Math.floor(k*(rows.length-1)/4));
      const x = L + step*(idx+0.5);
      out += '<text x="' + x + '" y="' + (H-10) + '" fill="' + palette.text + '" font-size="10" text-anchor="middle">' +
        new Date(Number(rows[idx].ts)).toLocaleDateString('fa-IR',{month:'2-digit',day:'2-digit'}) + '</text>';
    }
    svg.innerHTML = out;
  }

  async function loadChart() {
    const symbol = byId('chartSymbol')?.value || 'EURUSD';
    const timeframe = byId('chartTimeframe')?.value || 'M15';
    const meta = byId('chartMeta');
    if (!meta || typeof root.api !== 'function') return;
    meta.textContent = 'در حال دریافت کندل‌های تأییدشده…';
    try {
      const result = await root.api('/api/candles?symbol=' + encodeURIComponent(symbol) +
        '&timeframe=' + encodeURIComponent(timeframe) + '&limit=100');
      if (!result.valid || !Array.isArray(result.candles) || result.candles.length < 2) {
        drawCandles([]);
        meta.textContent = result.message || 'داده معتبر برای نمودار موجود نیست.';
        return;
      }
      drawCandles(result.candles);
      const last = result.last_candle_at ? new Date(result.last_candle_at).toLocaleString('fa-IR') : '—';
      meta.textContent = (symbol === 'EURUSD' ? 'EUR/USD' : 'GBP/USD') + ' · ' + timeframe +
        ' · ' + result.count + ' کندل بسته · منبع قیمت: ' + (result.source || 'تأییدنشده') +
        ' · آخرین کندل: ' + last;
    } catch (error) {
      drawCandles([]);
      meta.textContent = error && error.message ? error.message : 'دریافت نمودار ناموفق بود.';
    }
  }

  root.drawCandles = drawCandles;
  root.loadChart = loadChart;
  if (root.document) {
    byId('refreshChart')?.addEventListener('click', loadChart);
    byId('chartSymbol')?.addEventListener('change', loadChart);
    byId('chartTimeframe')?.addEventListener('change', loadChart);
  }
})(typeof window !== 'undefined' ? window : globalThis);
