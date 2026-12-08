package app.forex.signal.analyst;

import android.content.BroadcastReceiver;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.content.Intent;
import android.media.AudioAttributes;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

public final class NewsAlertReceiver extends BroadcastReceiver {
    private static final String CHANNEL_ID = "elia_trade_news_alerts_v3";

    @Override public void onReceive(Context context, Intent intent) {
        if (intent == null) return;
        String title = intent.getStringExtra("title");
        String body = intent.getStringExtra("body");
        int id = intent.getIntExtra("notification_id", 7413);
        NotificationManager manager = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager == null) return;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && manager.getNotificationChannel(CHANNEL_ID) == null) {
            NotificationChannel channel = new NotificationChannel(CHANNEL_ID, "هشدار صوتی و متنی اخبار مهم Elia Trade", NotificationManager.IMPORTANCE_HIGH);
            channel.setDescription("هشدارهای ۸ ساعت، ۱ ساعت و ۳۰ دقیقه قبل از اخبار مهم");
            channel.enableVibration(true);
            channel.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
            channel.setSound(Settings.System.DEFAULT_NOTIFICATION_URI,
                new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
            manager.createNotificationChannel(channel);
        }
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            ? new Notification.Builder(context, CHANNEL_ID)
            : new Notification.Builder(context).setSound(Uri.parse("content://settings/system/notification_sound"));
        builder.setSmallIcon(R.drawable.ic_stat_notification)
            .setContentTitle(title == null ? "Elia Trade" : title)
            .setContentText(body == null ? "هشدار خبر اقتصادی مهم" : body)
            .setStyle(new Notification.BigTextStyle().bigText(body == null ? "هشدار خبر اقتصادی مهم" : body))
            .setAutoCancel(true).setDefaults(Notification.DEFAULT_SOUND | Notification.DEFAULT_VIBRATE)
            .setVisibility(Notification.VISIBILITY_PUBLIC).setCategory(Notification.CATEGORY_EVENT)
            .setTicker("IMPORTANT NEWS – HIGH TRADING RISK").setPriority(Notification.PRIORITY_HIGH);
        manager.notify(id, builder.build());
    }
}
