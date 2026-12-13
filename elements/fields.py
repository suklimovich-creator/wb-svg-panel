"""Общие поля редактора для пакетов элементов."""
POWER = {'command_on': ('Команда включения', 'text'), 'command_off': ('Команда выключения', 'text')}
TEMPERATURE = {'temp_min': ('Минимальная температура', 'number'),
               'temp_max': ('Максимальная температура', 'number')}
SCALE = {'scale_min': ('Начало шкалы', 'number'), 'scale_max': ('Конец шкалы', 'number'),
         'dial': ('Циферблат', 'boolean'), 'step': ('Шаг уставки', 'positive')}
AXES = {'grid_labels': ('Значения на сетке', 'boolean'), 'time_labels': ('Подписи времени', 'boolean')}
COVER = {'inverted': ('Обратное направление', 'boolean'), 'facing': ('Направление окна', 'text'),
         'location': ('Координаты окна', 'json', '{"lat":55.75,"lon":37.62}'),
         'weather': ('Устройство погоды', 'text'), 'look': ('Оформление', 'text'),
         'command_open': ('Команда открытия', 'text'), 'command_close': ('Команда закрытия', 'text'),
         'command_stop': ('Команда остановки', 'text')}
CALENDARS = ('Календари', 'json', '["family","work"]')
LIST = ('Имя списка', 'text')
DEVICE = ('Устройство', 'text')
LOOK = ('Оформление', 'text')
VIEW = ('Режим отображения', 'text')
GRID = ('Шаг сетки', 'positive')
WEATHER_FIELDS = {'device': ('Устройство погоды', 'text'), 'hours': ('Число часов', 'integer', 1, 24)}
