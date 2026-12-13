def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_info, cameras, quote)
    # Экран ходит только на наши относительные адреса. Имя камеры из
    # конфига кодируется, а host/user/password наружу не попадают.
    name = conf.get("camera") or conf.get("name")
    if config is None:
        cam = cameras.get(str(name)) if name else None
    else:
        definition = (config.get("cameras") or {}).get(str(name))
        cam = cameras.Camera(str(name), definition) if isinstance(definition, dict) else None
    if cam is None:
        return _info(title or "Камера", w, note="не настроена")
    base = "/cam/%s" % quote(str(name), safe="")
    out = {"type": "camera", "title": title or str(cam.title), "w": w,
           "snapshot": base + ".jpg"}
    if cam.stream_path:
        out["stream"] = base + ".mjpeg?width=480&fps=5"
    return out
