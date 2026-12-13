def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_cover_pad, _info, _t)
    # Положение - роль target (у шторы state - это «едет/стоит»).
    return _info(title or "Штора", w, _t(bound, "target") or _t(bound, "left"), "%", 0,
                 pad=_cover_pad(conf, bound, kind), invert=bool(conf.get("inverted")))
