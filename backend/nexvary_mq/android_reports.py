"""Render the filtered Android worker report for authorized downloads."""

import json
import re
from html import escape

COPY = {
    "en": {
        "title": "Android test report", "application": "Application", "device": "Device",
        "scenario": "Scenario", "duration": "Duration (ms)", "inference": "AI requests",
        "mode": "Mode", "deterministic": "Deterministic", "result": "Result",
        "step": "Step", "outcome": "Outcome", "evidence": "Screenshot",
        "passed": "Passed", "failed": "Failed", "error": "Execution error",
        "cancelled": "Cancelled", "timed_out": "Timed out",
        "unexpected_text": "The displayed text differs from the expected text.",
        "expected_element_missing": "The expected element was missing.",
        "limitations": "The export contains the worker's scoped observations. Open screenshots from the authorized dashboard.",
    },
    "ar": {
        "title": "تقرير اختبار أندرويد", "application": "التطبيق", "device": "الجهاز",
        "scenario": "السيناريو", "duration": "المدة (مللي ثانية)", "inference": "طلبات الاستدلال",
        "mode": "الوضع", "deterministic": "حتمي", "result": "النتيجة",
        "step": "الخطوة", "outcome": "الحالة", "evidence": "لقطة الشاشة",
        "passed": "ناجح", "failed": "فاشل", "error": "خطأ في التنفيذ",
        "cancelled": "ملغى", "timed_out": "انتهت المهلة",
        "unexpected_text": "النص المعروض يختلف عن النص المتوقع.",
        "expected_element_missing": "العنصر المتوقع غير موجود.",
        "limitations": "يعرض التقرير ملاحظات العامل ضمن النطاق المصرح. يمكن فتح اللقطات من لوحة التحكم المصرح بها.",
    },
}


def format_report(report, extension, locale, evidence_base):
    if extension == "json":
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n", "application/json"
    copy = COPY[locale]
    app, device = report["app"], report["device"]
    facts = {
        copy["application"]: f'{app["package"]} · {app.get("version_name", app.get("version_code", "—"))}',
        copy["device"]: f'{device["type"]} · {device.get("android_release", "—")}',
        copy["scenario"]: report["scenario"]["id"],
        copy["mode"]: copy["deterministic"],
        copy["result"]: copy.get(report["status"], report["status"]),
        copy["duration"]: report["duration_ms"],
        copy["inference"]: report["inference_requests"],
    }
    steps = []
    for step in report["steps"]:
        status = copy.get(step["status"], step["status"])
        if failure := step.get("failure"):
            status += " · " + copy.get(failure, failure)
        path = step.get("screenshot", {}).get("path", "")
        link = f"{evidence_base}/{path}" if re.fullmatch(r"step-[0-9]{2}\.png", path) else ""
        steps.append((step["id"], status, link))
    if extension == "md":
        def text(value):
            return re.sub(r"([\\`*_{}\[\]()#+\-.!|])", r"\\\1", escape(str(value))).replace("\n", " ")

        lines = [f'# {copy["title"]}', ""]
        lines.extend(f"- **{label}** · {text(value)}" for label, value in facts.items())
        lines.append("")
        for identifier, status, link in steps:
            line = f"1. {text(identifier)} · {text(status)}"
            if link:
                line += f' · [{copy["evidence"]}]({link})'
            lines.append(line)
        lines.extend(("", copy["limitations"], ""))
        return "\n".join(lines), "text/markdown"

    direction = "rtl" if locale == "ar" else "ltr"
    items = "".join(f"<dt>{label}</dt><dd><bdi>{escape(str(value))}</bdi></dd>" for label, value in facts.items())
    rows = []
    for identifier, status, link in steps:
        evidence = f'<a href="{escape(link)}">{copy["evidence"]}</a>' if link else "—"
        rows.append(f"<tr><td><bdi>{escape(identifier)}</bdi></td><td>{escape(status)}</td><td>{evidence}</td></tr>")
    header = "".join(f'<th scope="col">{copy[key]}</th>' for key in ("step", "outcome", "evidence"))
    title = copy["title"]
    html = (
        f'<!doctype html><html lang="{locale}" dir="{direction}"><meta charset="utf-8">'
        f"<title>{title}</title><h1>{title}</h1><dl>{items}</dl>"
        f'<table><thead><tr>{header}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
        f'<p>{copy["limitations"]}</p></html>\n'
    )
    return html, "text/html"
