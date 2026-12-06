نسخه فعلی: مراحل ۱۰۰۵۶ تا ۱۰۰۶۰.
آزمون کامل: ۱۱۲۶ passed و ۶ subtests passed.
گام بیرونی لازم: مالک باید میزبان ابری، دامنه و remote object storage را فراهم کند؛ rclone config را خارج از repo نصب کند؛ systemd timer را فعال کند؛ سپس upload و restore واقعی را با runbook آزمایش کند.
پس از جمع‌آوری شواهد، دروازه `scripts/cloud_final_acceptance_gate.py` باید اجرا شود. بدون شواهد واقعی نتیجه باید BLOCKED بماند.
هیچ معامله خودکار اضافه نشود: execution_enabled=false, deployment_allowed=false, orders_sent=0.
