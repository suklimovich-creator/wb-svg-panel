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
               current_label="сейчас ", manual="Скопируйте отчёт", on="Вкл.", off="Выкл.", unavailable="Нет связи",
               # LANG-4: основной интерфейс страницы.
               loading="загрузка…", waiting="Ожидание соединения…", panels="Панели",
               menu_cols="Плиток в ряд", theme="Тема", language="Язык",
               lang_auto="Автоматически", auto="авто", as_config="как в конфиге",
               this_device="Это устройство", renderer="Отображение панели",
               v2_control="V2 · управление", v2_view="V2 · просмотр",
               sections="Разделы", all_themes="все темы…",
               all_themes_page="все темы на витрине…", voice_check="VOICE · Проверить команду",
               pad_close="Окно на весь экран закрывается само", saver="Заставка",
               saver_none=": у этой панели нет", show_now="показать",
               knobs="Ручки шлют", on_release="по отпускании", immediately="сразу",
               gestures="Жесты на плитках", enabled="есть", disabled="нет",
               lite_weak="облегчённо", as_is="как есть",
               to_v1="В V1", to_v2="В V2", s_abbr=" с", min_abbr=" мин",
               col_abbr=" кол.", mode_word="вид", theme_word="тема",
               conn_stale="Нет связи · данные устарели", auth="Требуется вход",
               login="Войти", reload_panel="Обновить панель",
               update_available="Доступна новая версия панели",
               incompatible="Для управления обновите панель",
               # LANG-5: состояния простых плиток.
               tile_on="Вкл", tile_off="Выкл", leak="Протечка", dry="Сухо",
               reset_ask="сбросьте", reset_short="Сбросьте", no_data="нет данных",
               no_data_short="Нет данных", water_open="вода открыта",
               water_closed="вода перекрыта", water_some="перекрыта"),
    "en": dict(save="Save to WB", saved="Saved to WB", saving="Saving…",
               retry="Error · retry", reports="Reports", copy="Copy report",
               copied="Copied", more="Details", less="Summary", fold="Collapse",
               expand="Metrics", test="10 switches", stop="Stop", wait="Wait for the test",
               current_label="now ", manual="Copy the report", on="On", off="Off", unavailable="Offline",
               loading="Loading…", waiting="Waiting for connection…", panels="Panels",
               menu_cols="Tiles per row", theme="Theme", language="Language",
               lang_auto="Automatic", auto="auto", as_config="as configured",
               this_device="This device", renderer="Panel renderer",
               v2_control="V2 · control", v2_view="V2 · view",
               sections="Sections", all_themes="all themes…",
               all_themes_page="all themes in the gallery…", voice_check="VOICE · Test a command",
               pad_close="Fullscreen window closes automatically", saver="Screensaver",
               saver_none=": not available on this panel", show_now="show now",
               knobs="Knobs send", on_release="on release", immediately="immediately",
               gestures="Tile gestures", enabled="on", disabled="off",
               lite_weak="lightweight", as_is="as is",
               to_v1="To V1", to_v2="To V2", s_abbr=" s", min_abbr=" min",
               col_abbr=" col.", mode_word="layout", theme_word="theme",
               conn_stale="No connection · data is stale", auth="Sign in required",
               login="Sign in", reload_panel="Reload panel",
               update_available="A new panel version is available",
               incompatible="Update the panel to control devices",
               tile_on="On", tile_off="Off", leak="Leak", dry="Dry",
               reset_ask="reset", reset_short="Reset", no_data="no data",
               no_data_short="No data", water_open="water on",
               water_closed="water off", water_some="off"),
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
        [s["title"], [[b["rows"], [{k: v for k, v in t.items() if k not in ("state", "data", "data_rev")}
                                     for t in b["tiles"]]] for b in s["blocks"]]]
        for s in result["sections"]]
    return hashlib.sha256(json.dumps(static, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:20]
