#!/usr/bin/env python3
"""Static release gate for ELIA QUANT mobile page isolation and news-impact rules."""
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[1]
html = (root / "app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
js = (root / "app/quant_lab/mobile/static/quant.js").read_text(encoding="utf-8")
css = (root / "app/quant_lab/mobile/static/quant.css").read_text(encoding="utf-8")

def require(condition, message):
    if not condition:
        raise SystemExit("FAIL: " + message)
    print("PASS: " + message)

nav = re.search(r'<nav class="tabs"[^>]*>(.*?)</nav>', html, re.S)
require(nav is not None, "navigation exists")
tabs = re.findall(r'data-tab="([^"]+)"', nav.group(1))
panels = re.findall(r'data-panel="([^"]+)"', html)
tiles = re.findall(r'data-home-tab="([^"]+)"', html)
require(len(tabs) == 15 and len(set(tabs)) == 15, "14 specialist tabs plus one home dashboard; no duplicate tabs")
require(set(tabs) == set(panels) and len(panels) == 15, "every tab has exactly one matching isolated panel")
require(set(tiles) == set(tabs) - {"analysis"} and len(tiles) == 14, "home navigation exposes all 14 specialist pages")
require('data-shared-scope="home-only"' in html and 'body:not([data-active-tab="analysis"]) .hero[data-shared-scope="home-only"]{display:none!important}' in css, "dashboard hero is hidden outside home")
main_at = html.find("<main>")
banner_at = html.find('id="globalCurrencyImpactBanner"')
require(main_at > 0 and 0 <= banner_at < main_at, "only the explicitly shared currency-impact ribbon sits outside page panels")
require("USD، EUR، GBP و JPY" in html, "news page explicitly covers USD, EUR, GBP and JPY")
require("['USD','EUR','GBP','JPY']" in js, "news processing accepts all four currencies")
require("if(currency==='JPY')return pairMove('USDJPY',true);" in js, "JPY direction is derived with the correct USDJPY inversion")
require("eventAt-beforeAt>10*60_000" in js and "now-afterAt>10*60_000" in js, "stale pre/post-event market candles are rejected")
require("afterAt-eventAt<8*60_000" in js, "post-release reaction requires at least eight minutes of market data")
require("expires_at_ms:Math.min(at+30*60_000,now+30*60_000)" in js, "each confirmed impact expires no later than 30 minutes after release")
require("setInterval(loadLatestMarketData,60000);" in js, "market/news freshness polling is limited to once per 60 seconds")
print("ELIA QUANT mobile news/page release audit: PASS")
