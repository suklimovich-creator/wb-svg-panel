def esp_tile(kind, conf, bound, title, w, config):
    from wbpanel.web_screen import (_scenes_tile)
    # С 1.77 - одна плитка-набор; экраны до 0.10 раскладывали её на
    # отдельные плитки сцен и этот тип не покажут.
    return _scenes_tile(conf, w)
