"""Library form metadata for options consumed by the tile renderers."""

COMMON = {
    'title': ('Название', 'text'), 'w': ('Базовая ширина', 'size'),
    'h': ('Базовая высота', 'size'), 'icon': ('Иконка', 'text'),
    'subtitle': ('Подзаголовок', 'text'), 'color': ('Цвет плитки', 'text'),
    'show_status': ('Показывать состояние', 'boolean'),
    'stale_after': ('Время до устаревания, с', 'nonnegative'),
}
