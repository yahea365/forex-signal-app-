from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_quant_dashboard_keeps_three_fx_pairs_and_professional_pair_and_dxy_charts():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert all(f'value="{symbol}"' in html for symbol in ("EURUSD", "GBPUSD", "USDJPY"))
    assert 'id="dxyChartOutput"' in html
    assert "renderProCandleChart('dxyChartOutput'" in js
    assert "SMA 20 / SMA 50" in js
    assert "MACD 12 / 26 / 9" in js
    assert "RSI 14" in js


def test_quant_news_ui_scopes_events_and_schedules_native_pre_release_alerts():
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert "function renderNewsPage(data)" in js
    assert "['USD','EUR','GBP','JPY']" in js
    assert "USD/JPY" in js
    assert "صعودی بر USD/JPY" in js
    assert "نزولی بر USD/JPY" in js
    assert "windows=[480,60,30,15,2]" in js
    assert "api('/api/quant/news/refresh',{})" in js
    assert "bridge.scheduleNotification(fireAt" in js
    assert "bridge.requestNotificationPermission()" in js
    assert "bridge.cancelScheduledNotification(key)" in js
    assert "Number(saved[key])===fireAt" in js
    assert "به‌تنهایی سیگنال را مسدود نمی‌کند" in js


def test_quant_bundle_version_is_bumped_for_engine_repair_release():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "elia-quant-android.yml").read_text(encoding="utf-8")
    assert "1.4.2" in html
    assert "1.3.1" not in html
    assert "PfxVersionCode=29" in workflow
    assert "PfxVersionName=1.4.2" in workflow


def test_news_ui_includes_thirty_minute_three_color_impact_ribbon():
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    css = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.css").read_text(encoding="utf-8")
    assert "30*60_000" in js
    assert "news-impact-ribbon" in js
    assert "news-impact-ribbon.red" in css
    assert "news-impact-ribbon.yellow" in css
    assert "news-impact-ribbon.white" in css


def test_global_news_impact_ribbon_is_present_and_refreshed_outside_news_tab():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert 'id="newsUpcomingImpactBanner"' in html
    assert "function renderGlobalNewsImpact(data)" in js
    assert "renderGlobalNewsImpact(data)" in js


def test_autotrade_settings_live_on_dedicated_page_not_home_hero():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    assert 'data-tab="autotrade"' in html
    auto = html.split('id="panel-autotrade"', 1)[1].split('id="panel-settings"', 1)[0]
    for element_id in ("mt4Broker", "mt4AutoTrading", "saveMt4Settings", "exportMt4Set", "ledgerKey", "saveLedgerKey"):
        assert f'id="{element_id}"' in auto
    hero = html.split('<section class="hero">', 1)[1].split("</section>", 1)[0]
    assert "settings-jump" not in hero and "mt4" not in hero.lower()
    assert 'id="ledgerKey"' not in html.split('id="panel-settings"', 1)[1]


def test_quant_draw_theme_vazirmatn_and_entry_button():
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.css").read_text(encoding="utf-8")
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert 'value="quant-draw"' in html and 'id="eliaThemeSelect"' in html
    assert 'font-family:"Vazirmatn"' in css and (ROOT / "app" / "quant_lab" / "mobile" / "static" / "Vazirmatn.woff2").stat().st_size > 10000
    assert "stroke-dashoffset" in css and "qd-card.buy" in css and "qd-card.sell" in css and "qd-card.wait" in css
    assert "'quant-draw'" in js and "@media(max-width:520px){.qd-landing" in css


def test_closed_market_charts_use_cached_real_candles_without_fabrication():
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    html = (ROOT / "app" / "quant_lab" / "mobile" / "index.html").read_text(encoding="utf-8")
    assert "elia_quant_chart_cache_v1" in js and "function marketClosedInfo" in js
    assert "chartBarsFor('DXY|H1'" in js and "chartBarsFor(sym+'|'+tf" in js
    assert "MARKET CLOSED" in js and "LAST AVAILABLE" in js
    assert 'id="chartClosedBanner"' in html and 'id="dxyClosedBanner"' in html
    assert "Math.random" not in js


def test_autotrade_settings_grouped_in_cards_and_not_on_account_page():
    import re
    from pathlib import Path
    html = Path("app/quant_lab/mobile/index.html").read_text(encoding="utf8")
    panel = html.split('id="panel-autotrade"')[1].split('id="panel-settings"')[0]
    account = html.split('id="panel-settings"')[1].split("</section>")[0]
    ids = set(re.findall(r'id="(mt4\w+)"', panel))
    assert len(ids) >= 28 and "mt4Broker" in ids and "mt4AccountType" in ids and "mt4MaxSpread" in ids
    assert panel.count('class="at-card') >= 8
    assert "mt4" not in account and "ledgerKey" not in account


def test_news_alerts_use_exact_high_impact_schedule_and_hide_event_names_in_global_currency_banner():
    js = (ROOT / "app" / "quant_lab" / "mobile" / "static" / "quant.js").read_text(encoding="utf-8")
    assert "windows=[480,60,30,15,2]" in js
    assert "هشدارهای بومی خبرهای پراثر" in js
    assert "state[identity]={currency,direction,detected_at_ms:now,expires_at_ms:now+30*60_000,event_at_ms:at}" in js
    assert "escapeHtml(item.name)" not in js


def test_weekly_news_rollover_and_trailing_stop_routes_are_exposed_as_advisory_only():
    api = (ROOT / "app" / "quant_lab" / "api.py").read_text(encoding="utf-8")
    assert "sync_weekly_news" in api
    assert '"/api/quant/news/week"' in api
    assert '"/api/quant/news/refresh"' in api
    assert "refresh_biquote_calendar(force_refresh=True)" in api
    assert '"/api/quant/trailing-stop/suggest"' in api
    trailing = (ROOT / "app" / "quant_lab" / "smart_trailing_stop.py").read_text(encoding="utf-8")
    assert "execution_enabled=False" in trailing
