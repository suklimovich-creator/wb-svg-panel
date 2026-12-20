"""Public V2 metadata. Never serialize raw YAML, command bindings or screen payloads."""
import hashlib
import json

from .assemble import section_mode
from .client_grid import plan

VERSION = "2.1"
LANGUAGES = {
    "ru": dict(save="Сохранить на WB", saved="Сохранено на WB", saving="Сохранение…",
               retry="Ошибка · повторить", reports="Отчёты", copy="Копировать отчёт",
               copied="Скопировано", more="Подробнее", less="Кратко", fold="Свернуть",
               expand="Замеры", test="10 переходов", stop="Стоп", wait="Дождитесь теста",
               manual="Скопируйте отчёт", on="Вкл.", off="Выкл.", unavailable="Нет связи"),
    "en": dict(save="Save to WB", saved="Saved to WB", saving="Saving…",
               retry="Error · retry", reports="Reports", copy="Copy report",
               copied="Copied", more="Details", less="Summary", fold="Collapse",
               expand="Metrics", test="10 switches", stop="Stop", wait="Wait for the test",
               manual="Copy the report", on="On", off="Off", unavailable="Offline"),
}


def descriptor(panel, panels, language=None):
    lang = (language or "ru").lower().split("-")[0]
    if lang not in LANGUAGES:
        lang = "ru"
    return dict(schema="wb.panel", version=VERSION, renderer="svg", unit=0.5,
                mode=section_mode(panel), dock="bottom" if str(panel.get("tabs")).lower() == "bottom" else "top",
                grid=plan(panel, panels), locale=lang, messages=LANGUAGES[lang])


def revision(result):
    """Fingerprint of presentation and available commands, excluding measurements."""
    static = {k: v for k, v in result.items() if k != "sections"}
    static["sections"] = [
        [s["title"], [[b["rows"], [{k: v for k, v in t.items() if k != "state"}
                                     for t in b["tiles"]]] for b in s["blocks"]]]
        for s in result["sections"]]
    return hashlib.sha256(json.dumps(static, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:20]
