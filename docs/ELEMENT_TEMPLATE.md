# Как добавить тип элемента

Рабочий пример находится в [tests/fixtures/example_sensor](../tests/fixtures/example_sensor).
Он показывает показание с единицей измерения. В тесте регистрация временная.
В рабочей панели пример не появляется.

1. Скопируйте каталог в `elements/my_sensor/`. В metadata.py поменяйте KIND
   на my_sensor. В tile.py переименуйте класс. Унаследованный Value уже
   реализует prepare и вывод показания. Для другой логики используйте Tile.
2. В модуле сборки wbpanel/tiles.py после загрузки базовых типов явно подключите
   класс. Не импортируйте tile.py из __init__.py пакета.

   ```python
   from elements.my_sensor import metadata
   from elements.my_sensor.tile import MySensor
   from .registry import tile
   tile(metadata.KIND)(MySensor)
   ```

3. Заполните контракт ниже и добавьте ветку макроса в templates/panel.svg.j2.
   Для basic.tile_value работает штатная ветка по умолчанию.
4. Добавьте пример конфигурации, строку в ELEMENTS_INVENTORY.md и сценарий
   в CASES теста element_contract_check.py. Обновите ожидаемый порядок REGISTRY.

## Контракт metadata.py

| Поле | Содержимое |
| --- | --- |
| KIND | Уникальное имя типа, совпадает с каталогом и ключом REGISTRY |
| ROLES | Кортеж имён из wbpanel/roles.py в порядке привязки |
| EDITOR_BINDINGS | Словарь подписей привязок, допускается пустой |
| EDITOR_PROPERTIES | Поле → кортеж из подписи, типа контрола и его параметров |
| SVG_TEMPLATE | Имя макроса с префиксом модуля |
| ESP | Словарь с type (строка либо None) и логическим skip_without_state |

Функция adapter.esp_tile(kind, conf, bound, title, w, config) возвращает словарь
для экрана либо None. Общие адаптеры можно импортировать, как в примере.
Поле element класса указывает на пакет. Проверка check_packages сверяет
метаданные, класс, сигнатуру адаптера и диспетчер SVG.

## Приёмка

- [ ] Проверить привязки, отсутствие данных, offline, readonly и восстановление связи.
- [ ] Проверить зоны, команды, белый список и отсутствие команд у сенсора.
- [ ] Проверить размеры с шагом 0,5, темы, подписи и доступность кнопок.
- [ ] Проверить SVG, мобильное касание, fullscreen, выход и заставку.
- [ ] Проверить JSON ESP, отсутствие секретов и работу без подключённого экрана.
- [ ] Проверить формы, сохранение, миграцию и откат на копии YAML.
- [ ] Обновить документацию и выполнить проверки из корня проекта.

```sh
python3 tools/element_inventory.py --check-doc docs/ELEMENTS_INVENTORY.md
python3 tests/element_contract_check.py
python3 tests/editor_check.py
python3 tests/screen_tiles_check.py
python3 tests/render_check.py --soft
node tests/browser_check.js
```
