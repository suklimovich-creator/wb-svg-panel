def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import _info
    return _info(title or kind, w, note="на панели")
