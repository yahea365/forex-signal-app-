# راهنمای کوتاه مالک برای پشتیبان‌گیری خارج از سرور

- فایل محرمانه rclone را خارج از پروژه نگه دارید: `/etc/fx-market-analyst/rclone/rclone.conf`.
- remote را به فضای object storage متعلق به خودتان متصل کنید. ترجیحاً versioning و object lock/immutability را در پنل ارائه‌دهنده فعال کنید.
- مجوز فایل config: `root:10001`, `0440`؛ مجوز پوشه: `root:10001`, `0750`.
- متغیر مقصد remote در `/etc/fx-market-analyst/offsite-backup.env` قرار می‌گیرد و secret نیست؛ فایل باید `root:root`, `0600` باشد.
- واحد systemd روزانه اجرا می‌شود؛ وضعیت را با `systemctl list-timers` و `journalctl -u fx-offsite-backup.service` ببینید.
- Restore فقط به مسیر قرنطینه در volume پشتیبان انجام می‌شود؛ هیچ دستور جایگزینی دیتابیس زنده وجود ندارد.
- تا زمانی که آپلود و restore واقعی از شبکه بیرونی انجام نشده، دروازه انتشار باید BLOCKED باقی بماند.

## ساخت بسته شواهد و ارزیابی نهایی
پس از اجرای موفق backup و restore، رسیدها در volume قرار دارند. آن‌ها را به محیط امن مالک کپی کنید (این دو فایل نباید حاوی credential باشند):
- `/var/lib/fxapp-backups/<backup-name>.offsite-backup.json`
- `/var/lib/fxapp-backups/restore-drill-<backup-name>/<backup-name>.offsite-restore.json`

سپس:
`python scripts/cloud_offsite_evidence.py backup-receipt.json restore-receipt.json offsite-dr-evidence.json`

در سندی بر پایه `CLOUD_FINAL_ACCEPTANCE_TEMPLATE.example.json`، محتوای JSON تولیدشده را در `offsite_dr_evidence` قرار دهید. فقط پس از اثبات staging بیرونی، پایش/هشدار واقعی و تأیید مالک، سه فیلد بولی دیگر را true کنید. دروازه:
`python scripts/cloud_final_acceptance_gate.py final-evidence.json`

مقادیر true نباید صرفاً برای عبور از دروازه تنظیم شوند؛ باید پشتوانه آزمون و تأیید واقعی داشته باشند.
