package app.forex.signal.analyst;

import android.Manifest;
import android.app.Activity;
import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.provider.Settings;
import android.media.AudioAttributes;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.net.Uri;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.ExistingWorkPolicy;
import androidx.work.OneTimeWorkRequest;
import androidx.work.NetworkType;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;

import java.util.concurrent.TimeUnit;

import java.util.concurrent.atomic.AtomicInteger;

public final class MainActivity extends Activity {
    private static final String CHANNEL_ID = "elia_trade_news_alerts_v3";
    private static final int REQUEST_NOTIFICATIONS = 7412;
    private static final int REQUEST_CREATE_MT4_SET = 7413;
    private String pendingMt4SetContent = null;
    private static final AtomicInteger NOTIFICATION_IDS = new AtomicInteger(100);
    private WebView webView;
    private final boolean onlineBuild = "online".equals(BuildConfig.FLAVOR);
    private Uri onlineOrigin;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        createNotificationChannel();
        if (onlineBuild) {
            Uri configured = Uri.parse(BuildConfig.FX_API_BASE_URL == null ? "" : BuildConfig.FX_API_BASE_URL);
            if (!"https".equals(configured.getScheme()) || configured.getHost() == null ||
                configured.getUserInfo() != null || configured.getQuery() != null || configured.getFragment() != null) {
                finish();
                return;
            }
            onlineOrigin = new Uri.Builder().scheme("https").encodedAuthority(configured.getEncodedAuthority()).build();
            scheduleBackgroundSignalChecks();
        }
        webView = new WebView(this);
        webView.setBackgroundColor(0xFF0B1220);
        webView.getSettings().setJavaScriptEnabled(true);
        webView.getSettings().setDomStorageEnabled(true);
        // Keep the HTTPS backend as the document origin so API fetches remain same-origin,
        // but serve the 1.4.6 HTML/CSS/JS from this APK to prevent stale server UI fallback.
        webView.getSettings().setCacheMode(onlineBuild ? android.webkit.WebSettings.LOAD_NO_CACHE : android.webkit.WebSettings.LOAD_DEFAULT);
        if (onlineBuild) {
            // Refresh the online UI automatically; users should never need to clear app cache manually.
            webView.clearCache(true);
            webView.clearHistory();
            webView.clearFormData();
        }
        webView.getSettings().setAllowFileAccess(!onlineBuild);
        webView.getSettings().setAllowContentAccess(false);
        webView.getSettings().setAllowFileAccessFromFileURLs(false);
        webView.getSettings().setAllowUniversalAccessFromFileURLs(false);
        webView.getSettings().setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        webView.getSettings().setJavaScriptCanOpenWindowsAutomatically(false);
        webView.getSettings().setSupportMultipleWindows(false);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) webView.getSettings().setSafeBrowsingEnabled(true);
        webView.addJavascriptInterface(new AndroidNotificationBridge(), "FXAndroidBridge");
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return interceptPackagedUiAsset(request.getUrl());
            }
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, String url) {
                return interceptPackagedUiAsset(Uri.parse(url == null ? "" : url));
            }
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !isPackagedAsset(request.getUrl());
            }
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return !isPackagedAsset(Uri.parse(url == null ? "" : url));
            }
        });
        setContentView(webView);
        boolean restored = false;
        if (!onlineBuild && savedInstanceState != null) {
            Bundle webState = savedInstanceState.getBundle("elia_webview_state");
            if (webState != null) restored = webView.restoreState(webState) != null;
        }
        if (!restored) {
            webView.loadUrl(onlineBuild ? BuildConfig.FX_API_BASE_URL : "file:///android_asset/www/index.html");
        }
    }

    private void scheduleBackgroundSignalChecks() {
        getSharedPreferences("elia_quant_signal_notifications", MODE_PRIVATE)
            .edit().putLong("enabled_since_ms", System.currentTimeMillis()).apply();
        Constraints constraints = new Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build();
        PeriodicWorkRequest request = new PeriodicWorkRequest.Builder(SignalNotificationWorker.class, 15, TimeUnit.MINUTES).setConstraints(constraints).build();
        WorkManager.getInstance(getApplicationContext()).enqueueUniquePeriodicWork("elia-quant-background-signal-notifications", ExistingPeriodicWorkPolicy.KEEP, request);
    }

    private boolean isSameOnlineOrigin(Uri uri) {
        return onlineBuild && uri != null && "https".equals(uri.getScheme()) &&
            onlineOrigin.getHost().equalsIgnoreCase(uri.getHost()) &&
            onlineOrigin.getPort() == uri.getPort() && uri.getUserInfo() == null;
    }

    /**
     * Pin only the UI shell to the assets shipped in this APK. All /api/* requests
     * and all non-allowlisted paths continue to the HTTPS backend on the same origin.
     */
    private WebResourceResponse interceptPackagedUiAsset(Uri uri) {
        if (!isSameOnlineOrigin(uri)) return null;
        String path = uri.getPath();
        if (path == null || path.isEmpty()) path = "/";
        final String assetPath;
        final String mimeType;
        final String encoding;
        switch (path) {
            case "/":
            case "/index.html":
                assetPath = "www/index.html";
                mimeType = "text/html";
                encoding = "UTF-8";
                break;
            case "/static/quant.css":
                assetPath = "www/static/quant.css";
                mimeType = "text/css";
                encoding = "UTF-8";
                break;
            case "/static/quant.js":
                assetPath = "www/static/quant.js";
                mimeType = "application/javascript";
                encoding = "UTF-8";
                break;
            case "/static/runtime-config.js":
                assetPath = "www/static/runtime-config.js";
                mimeType = "application/javascript";
                encoding = "UTF-8";
                break;
            case "/static/Vazirmatn.woff2":
                assetPath = "www/static/Vazirmatn.woff2";
                mimeType = "font/woff2";
                encoding = null;
                break;
            default:
                return null;
        }
        try {
            Map<String, String> headers = new HashMap<>();
            headers.put("Cache-Control", "no-store, no-cache, must-revalidate");
            headers.put("Pragma", "no-cache");
            headers.put("X-Content-Type-Options", "nosniff");
            InputStream body = getAssets().open(assetPath);
            return new WebResourceResponse(mimeType, encoding, 200, "OK", headers, body);
        } catch (IOException error) {
            return null;
        }
    }

    private boolean isPackagedAsset(Uri uri) {
        if (onlineBuild) {
            return isSameOnlineOrigin(uri);
        }
        if (uri == null || !"file".equals(uri.getScheme()) || uri.getAuthority() != null) return false;
        String decoded = Uri.decode(uri.getPath() == null ? "" : uri.getPath());
        if (!decoded.startsWith("/android_asset/www/") || decoded.contains("\\")) return false;
        for (String segment : decoded.split("/")) if ("..".equals(segment) || ".".equals(segment)) return false;
        return true;
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(CHANNEL_ID, "هشدارهای صوتی و متنی اخبار ELIA QUANT", NotificationManager.IMPORTANCE_HIGH);
            channel.setDescription("هشدارهای صوتی و متنی اخبار مهم؛ نمایش روی صفحه قفل گوشی");
            channel.enableVibration(true);
            channel.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            channel.setSound(Settings.System.DEFAULT_NOTIFICATION_URI, new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) manager.createNotificationChannel(channel);
        }
    }

    private boolean hasPermission() {
        return Build.VERSION.SDK_INT < 33 ||
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED;
    }

    private final class AndroidNotificationBridge {
        @JavascriptInterface public boolean hasNotificationPermission() { return hasPermission(); }
        @JavascriptInterface public void requestNotificationPermission() {
            runOnUiThread(() -> {
                if (Build.VERSION.SDK_INT >= 33 && !hasPermission())
                    requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQUEST_NOTIFICATIONS);
            });
        }
        @JavascriptInterface public boolean showNotification(String rawTitle, String rawBody) {
            if (!hasPermission()) return false;
            final String title = safeText(rawTitle, BuildConfig.APP_LABEL, 64);
            final String body = safeText(rawBody, "هشدار بازار", 180);
            runOnUiThread(() -> {
                Notification.Builder builder = new Notification.Builder(MainActivity.this, CHANNEL_ID)
                    .setSmallIcon(R.drawable.ic_stat_notification).setContentTitle(title).setContentText(body)
                    .setStyle(new Notification.BigTextStyle().bigText(body)).setAutoCancel(true);
                NotificationManager manager = getSystemService(NotificationManager.class);
                if (manager != null) manager.notify(NOTIFICATION_IDS.incrementAndGet(), builder.build());
            });
            return true;
        }
        @JavascriptInterface public boolean scheduleNotification(long atMillis, String rawTitle, String rawBody, String stableKey) {
            if (!hasPermission() || atMillis <= System.currentTimeMillis() + 1000L) return false;
            String key = safeText(stableKey, "news-alert", 180);
            String title = safeText(rawTitle, BuildConfig.APP_LABEL, 64);
            String body = safeText(rawBody, "هشدار خبر مهم", 180);
            int requestCode = (key.hashCode() & 0x7fffffff);
            Intent intent = new Intent(MainActivity.this, NewsAlertReceiver.class);
            intent.setAction("app.forex.signal.analyst.NEWS_ALERT." + key);
            intent.putExtra("title", title);
            intent.putExtra("body", body);
            intent.putExtra("notification_id", requestCode);
            PendingIntent pending = PendingIntent.getBroadcast(MainActivity.this, requestCode, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            AlarmManager alarms = (AlarmManager) getSystemService(ALARM_SERVICE);
            if (alarms == null) return false;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, pending);
            } else {
                alarms.set(AlarmManager.RTC_WAKEUP, atMillis, pending);
            }
            return true;
        }
        @JavascriptInterface public boolean cancelScheduledNotification(String stableKey) {
            String key = safeText(stableKey, "news-alert", 180);
            int requestCode = (key.hashCode() & 0x7fffffff);
            Intent intent = new Intent(MainActivity.this, NewsAlertReceiver.class);
            intent.setAction("app.forex.signal.analyst.NEWS_ALERT." + key);
            PendingIntent pending = PendingIntent.getBroadcast(MainActivity.this, requestCode, intent,
                PendingIntent.FLAG_NO_CREATE | PendingIntent.FLAG_IMMUTABLE);
            if (pending == null) return true;
            AlarmManager alarms = (AlarmManager) getSystemService(ALARM_SERVICE);
            if (alarms != null) alarms.cancel(pending);
            pending.cancel();
            return true;
        }
        @JavascriptInterface public boolean saveTextFile(String rawName, String content) {
            if (content == null || content.length() > 30000) return false;
            final String name = safeText(rawName, "ELIA_QUANT_MT4.set", 80);
            runOnUiThread(() -> {
                pendingMt4SetContent = content;
                Intent create = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                create.addCategory(Intent.CATEGORY_OPENABLE);
                create.setType("application/octet-stream");
                create.putExtra(Intent.EXTRA_TITLE, name.endsWith(".set") ? name : name + ".set");
                try { startActivityForResult(create, REQUEST_CREATE_MT4_SET); }
                catch (Exception e) { pendingMt4SetContent = null; Toast.makeText(MainActivity.this, "ذخیره فایل تنظیمات در دسترس نیست.", Toast.LENGTH_LONG).show(); }
            });
            return true;
        }
        @JavascriptInterface public String getBuildMode() { return onlineBuild ? "online" : "offline-preview"; }
    }

    private static String safeText(String value, String fallback, int maxLength) {
        if (value == null) return fallback;
        String cleaned = value.replaceAll("[\\p{Cntrl}]", " ").trim();
        if (cleaned.isEmpty()) return fallback;
        return cleaned.length() > maxLength ? cleaned.substring(0, maxLength) : cleaned;
    }

    @Override protected void onSaveInstanceState(Bundle outState) {
        if (webView != null) {
            Bundle webState = new Bundle();
            webView.saveState(webState);
            outState.putBundle("elia_webview_state", webState);
        }
        super.onSaveInstanceState(outState);
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_CREATE_MT4_SET) return;
        if (resultCode != RESULT_OK || data == null || data.getData() == null || pendingMt4SetContent == null) {
            pendingMt4SetContent = null;
            return;
        }
        try (OutputStream out = getContentResolver().openOutputStream(data.getData())) {
            if (out == null) throw new IllegalStateException("Cannot open selected destination");
            out.write(pendingMt4SetContent.getBytes(StandardCharsets.UTF_8));
            Toast.makeText(this, "فایل تنظیمات MT4 ذخیره شد.", Toast.LENGTH_LONG).show();
        } catch (Exception e) {
            Toast.makeText(this, "ذخیره فایل ناموفق بود: " + e.getMessage(), Toast.LENGTH_LONG).show();
        } finally {
            pendingMt4SetContent = null;
        }
    }

    @Override protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.onResume();
            webView.resumeTimers();
        }
    }

    @Override public void onBackPressed() {
        // Keep the app open: leaving the account requires the explicit in-app Logout action.
        Toast.makeText(this, "برای خروج، از گزینه «خروج از حساب» در صفحه حساب استفاده کنید.", Toast.LENGTH_SHORT).show();
    }

    @Override protected void onDestroy() {
        if (webView != null) {
            webView.removeJavascriptInterface("FXAndroidBridge"); webView.destroy(); webView = null;
        }
        super.onDestroy();
    }
}
