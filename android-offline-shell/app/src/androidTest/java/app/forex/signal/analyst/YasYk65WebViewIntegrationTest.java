package app.forex.signal.analyst;

import static org.junit.Assert.*;

import android.app.Activity;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;

import org.junit.Test;
import org.junit.runner.RunWith;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

@RunWith(AndroidJUnit4.class)
public final class YasYk65WebViewIntegrationTest {
    private static WebView findWebView(View view) {
        if (view instanceof WebView) return (WebView) view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                WebView found = findWebView(group.getChildAt(i));
                if (found != null) return found;
            }
        }
        return null;
    }

    private static String evaluate(WebView webView, String script) throws Exception {
        CountDownLatch latch = new CountDownLatch(1);
        AtomicReference<String> result = new AtomicReference<>();
        webView.post(() -> webView.evaluateJavascript(script, value -> {
            result.set(value);
            latch.countDown();
        }));
        assertTrue("WebView JavaScript evaluation timed out: " + script,
                latch.await(20, TimeUnit.SECONDS));
        return result.get() == null ? "" : result.get();
    }

    private static void waitFor(WebView webView, String condition, int seconds, String message)
            throws Exception {
        long deadline = SystemClock.elapsedRealtime() + seconds * 1000L;
        String last = "";
        while (SystemClock.elapsedRealtime() < deadline) {
            last = evaluate(webView, condition);
            if ("true".equals(last)) return;
            SystemClock.sleep(300L);
        }
        fail(message + " (last JS result: " + last + ")");
    }

    @Test
    public void yasAndYk65RoutesFetchLiveDataAndRenderZoomableWavesInAndroidWebView()
            throws Exception {
        assertTrue("Online API origin must be configured",
                BuildConfig.FX_API_BASE_URL != null &&
                BuildConfig.FX_API_BASE_URL.startsWith("https://"));

        try (ActivityScenario<MainActivity> scenario =
                     ActivityScenario.launch(MainActivity.class)) {
            AtomicReference<WebView> webRef = new AtomicReference<>();
            scenario.onActivity(activity ->
                    webRef.set(findWebView(activity.getWindow().getDecorView())));
            WebView webView = webRef.get();
            assertNotNull("MainActivity must host a WebView", webView);

            waitFor(webView,
                    "document.readyState === 'complete' && !!document.querySelector('[data-tab=\\\"yas\\\"]')",
                    45, "Dashboard did not finish loading with YAS navigation");

            // Verify the real ELIA QUANT signal panel and its stop-loss safety rendering.
            evaluate(webView,
                    "document.querySelector('[data-tab=\\\"signals\\\"]').click(); true");
            waitFor(webView,
                    "(function(){var p=document.getElementById('signalsPageOutput');return !!p && p.querySelectorAll('.signal-card').length >= 3;})()",
                    60, "ELIA QUANT did not render signal/WAIT cards for the three FX pairs");
            String signalRiskAudit = evaluate(webView,
                    "(function(){var root=document.getElementById('signalsPageOutput');" +
                    "var active=root.querySelectorAll('.signal-buy,.signal-sell');" +
                    "var invalid=root.querySelectorAll('.signal-invalid-stop');" +
                    "var missing=[].slice.call(active).some(function(card){" +
                    "var stop=card.querySelector('.signal-price.stop-loss');" +
                    "return !stop || !stop.textContent || stop.textContent.includes('—');});" +
                    "return JSON.stringify({cards:root.querySelectorAll('.signal-card').length," +
                    "active:active.length,invalid:invalid.length,missingStop:missing});})()");
            assertFalse("Signal card/stop-loss audit returned no result", signalRiskAudit.isEmpty());
            assertTrue("Active signal cards must display a concrete stop-loss and invalid geometry must never be shown as tradable: " + signalRiskAudit,
                    signalRiskAudit.contains("\\\"invalid\\\":0") &&
                    signalRiskAudit.contains("\\\"missingStop\\\":false"));

            // Exercise the real dashboard tab and its same-origin iframe.
            evaluate(webView,
                    "document.querySelector('[data-tab=\\\"yas\\\"]').click(); true");
            waitFor(webView,
                    "!!document.querySelector('#panel-yas iframe')?.contentDocument?.getElementById('yasRefresh')",
                    30, "YAS iframe route did not load in WebView");

            evaluate(webView,
                    "document.querySelector('#panel-yas iframe').contentDocument.getElementById('yasRefresh').click(); true");
            waitFor(webView,
                    "(function(){var d=document.querySelector('#panel-yas iframe').contentDocument;var s=d&&d.getElementById('yasStatus');return !!s && (s.textContent.includes('آزمایش تکمیل شد') || s.textContent.includes('آزمایش انجام نشد'));})()",
                    45, "YAS API request did not complete");
            String yasStatus = evaluate(webView,
                    "document.querySelector('#panel-yas iframe').contentDocument.getElementById('yasStatus').textContent");
            assertTrue("YAS did not receive a valid shared market snapshot: " + yasStatus,
                    yasStatus.contains("آزمایش تکمیل شد") &&
                    yasStatus.contains("ELIA_QUANT_SHARED_READ_ONLY"));
            String yasCards = evaluate(webView,
                    "document.querySelector('#panel-yas iframe').contentDocument.getElementById('yasSignals').children.length");
            assertEquals("YAS must render both independent engine cards", "2", yasCards);

            // Navigate to YK65 through the actual dashboard tab.
            evaluate(webView,
                    "document.querySelector('[data-tab=\\\"yk65\\\"]').click(); true");
            waitFor(webView,
                    "!!document.querySelector('#panel-yk65 iframe')?.contentDocument?.getElementById('ykStatus')",
                    30, "YK65 iframe route did not load in WebView");
            waitFor(webView,
                    "(function(){var d=document.querySelector('#panel-yk65 iframe').contentDocument;var s=d&&d.getElementById('ykStatus');return !!s && (s.textContent.includes('وضعیت داده:') || s.textContent.includes('خطا در دریافت خروجی:'));})()",
                    60, "YK65 research API request did not complete");
            String ykStatus = evaluate(webView,
                    "document.querySelector('#panel-yk65 iframe').contentDocument.getElementById('ykStatus').textContent");
            assertTrue("YK65 did not receive research-engine data: " + ykStatus,
                    ykStatus.contains("وضعیت داده:"));

            String engineCount = evaluate(webView,
                    "String(document.querySelector('#panel-yk65 iframe').contentDocument.getElementById('ykEngines').children.length)");
            assertEquals("YK65 must render all eight engine outputs", "8", engineCount);

            String allLayersRendered = evaluate(webView,
                    "(function(){var d=document.querySelector('#panel-yk65 iframe').contentDocument;return ['D1','H4','M15','M5'].every(function(f){var s=d.getElementById('ykPath'+f);return !!s && s.innerHTML.includes('marker-end') && s.innerHTML.includes('polyline');});})()");
            assertEquals("All four forecast layers must contain historical and arrowed future paths",
                    "true", allLayersRendered);

            String zoomResult = evaluate(webView,
                    "(function(){var d=document.querySelector('#panel-yk65 iframe').contentDocument;var s=d.getElementById('ykPathD1');var before=Math.round(s.viewBox.baseVal.width);d.querySelector('[data-target=\\\"ykPathD1\\\"][data-yk-zoom=\\\"in\\\"]').click();var zoomed=Math.round(s.viewBox.baseVal.width);d.querySelector('[data-target=\\\"ykPathD1\\\"][data-yk-zoom=\\\"reset\\\"]').click();var reset=Math.round(s.viewBox.baseVal.width);return before+','+zoomed+','+reset;})()");
            assertEquals("D1 chart zoom-in and reset must change and restore the SVG viewBox",
                    "\\"1000,800,1000\\"", zoomResult);
        }
    }
}
