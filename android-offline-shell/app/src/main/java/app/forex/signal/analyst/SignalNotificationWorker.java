package app.forex.signal.analyst;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;

import androidx.annotation.NonNull;
import androidx.core.app.NotificationCompat;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

public final class SignalNotificationWorker extends Worker {
    private static final String CHANNEL_ID = "elia_quant_signal_alerts_v1";
    private static final String PREFS = "elia_quant_signal_notifications";
    private static final String LAST_ID = "last_signal_id";

    public SignalNotificationWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull @Override public Result doWork() {
        String base = BuildConfig.FX_API_BASE_URL;
        if (base == null || !base.startsWith("https://")) return Result.failure();
        HttpURLConnection connection = null;
        try {
            URL url = new URL(base.replaceAll("/+$", "") + "/api/quant/signals/history?limit=50");
            connection = (HttpURLConnection) url.openConnection();
            connection.setRequestMethod("GET");
            connection.setConnectTimeout(12000);
            connection.setReadTimeout(12000);
            connection.setUseCaches(false);
            int code = connection.getResponseCode();
            if (code != 200) return code >= 500 ? Result.retry() : Result.success();
            StringBuilder body = new StringBuilder();
            try (InputStream input = connection.getInputStream();
                 BufferedReader reader = new BufferedReader(new InputStreamReader(input, StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) body.append(line);
            }
            JSONArray items = new JSONObject(body.toString()).optJSONArray("items");
            if (items == null || items.length() == 0) return Result.success();
            SharedPreferences prefs = getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
            String previous = prefs.getString(LAST_ID, null);
            String newest = items.getJSONObject(0).optString("id", "");
            if (previous == null) {
                long enabledSince = prefs.getLong("enabled_since_ms", System.currentTimeMillis());
                for (int i = items.length() - 1; i >= 0; i--) {
                    JSONObject item = items.getJSONObject(i);
                    if (item.optLong("created_ms", 0L) >= enabledSince &&
                        isActive(item.optString("status", ""))) notifySignal(item);
                }
                prefs.edit().putString(LAST_ID, newest).apply();
                return Result.success();
            }
            boolean foundPrevious = false;
            for (int i = 0; i < items.length(); i++) {
                JSONObject item = items.getJSONObject(i);
                String id = item.optString("id", "");
                if (previous.equals(id)) { foundPrevious = true; break; }
                if ("OPEN".equals(item.optString("status", ""))) notifySignal(item);
            }
            prefs.edit().putString(LAST_ID, newest).apply();
            // If history rolled past the stored cursor, only notify the newest open setup once.
            if (!foundPrevious && items.length() > 0) {
                JSONObject item = items.getJSONObject(0);
                if ("OPEN".equals(item.optString("status", ""))) notifySignal(item);
            }
            return Result.success();
        } catch (Exception ex) {
            return Result.retry();
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private static boolean isActive(String status) {
        return "OPEN".equals(status) || "TP1".equals(status) || "TP2".equals(status);
    }

    private void notifySignal(JSONObject item) {
        Context context = getApplicationContext();
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return;
        NotificationManager manager = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager == null) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && manager.getNotificationChannel(CHANNEL_ID) == null) {
            NotificationChannel channel = new NotificationChannel(CHANNEL_ID, "اعلان سیگنال‌های ELIA QUANT", NotificationManager.IMPORTANCE_HIGH);
            channel.setDescription("سیگنال‌های پژوهشی جدید EURUSD و GBPUSD");
            channel.enableVibration(true);
            channel.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            manager.createNotificationChannel(channel);
        }
        String symbol = item.optString("symbol", "FX");
        String direction = item.optString("direction", "WAIT");
        String cycle = item.optString("cycle", "");
        String entry = item.optString("entry", "");
        String title = "ELIA QUANT · " + symbol;
        String text = direction + " · " + cycle + " · ورود " + entry;
        Notification notification = new NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_notification)
            .setContentTitle(title).setContentText(text)
            .setStyle(new NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true).setVisibility(NotificationCompat.VISIBILITY_PUBLIC).build();
        manager.notify((item.optString("id", "").hashCode() & 0x7fffffff), notification);
    }
}
