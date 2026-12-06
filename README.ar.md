# NEXVARY MQ

منصة جودة التطبيقات من Nexvary Inc. للاستضافة الذاتية واختبار تطبيقات Android وiOS والويب. الإصدار الأول المستهدف هو `0.1.0-alpha`. توفّر المرحلة الأولى لوحة تحكم بالعربية والإنجليزية وواجهة برمجة تدعم جلسات مشغّل واحد.

- [الحالة الحالية](CURRENT-STATUS.md)
- [دليل المساهمة](CONTRIBUTING.md)
- [خريطة الطريق](ROADMAP.md)
- [موقع الشركة](https://nexvary.com)

## التشغيل المحلي

ثبّت Python 3.12 وuv وNode.js 24 وnpm، ثم نفّذ الأوامر التالية من جذر المستودع:

```sh
uv sync --locked
npm --prefix frontend ci
npm --prefix frontend run build
uv run --locked uvicorn nexvary_mq.api:app --host 127.0.0.1 --port 3819
```

افتح `http://127.0.0.1:3819/` للوصول إلى لوحة التحكم. يمكنك تغيير اللغة والسمة من الإعدادات.
اتّبع [دليل النشر](docs/deployment/runbook.md) لتفعيل تسجيل دخول المشغّل، واطّلع على [دليل الاختبار](TESTING.md) لتشغيل الفحوص.
