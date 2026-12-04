(function () {
    'use strict';
    var cache = {};
    window.WBTopicLoad = function (key, fetch, done) {
        if (cache[key]) {
            if (cache[key].result) { done(null, cache[key].result); }
            else { cache[key].waiting.push(done); }
            return;
        }
        if (Object.keys(cache).length > 8) { cache = {}; }
        var entry = {waiting: [done]}; cache[key] = entry;
        fetch(function (error, result) {
            if (error) { delete cache[key]; } else { entry.result = result; }
            entry.waiting.forEach(function (callback) { callback(error, result); }); entry.waiting = [];
        });
    };
    window.WBTopicPicker = function (input, field, fetch, changed, select) {
        if (input.disabled || input.dataset.topicPicker) { return; }
        input.dataset.topicPicker = '1';
        var box = document.createElement('div'), info = document.createElement('small'), list = document.createElement('div');
        box.className = 'channel-picker'; list.className = 'channel-options';
        var open = document.createElement('button'); open.type = 'button'; open.textContent = 'Подобрать канал';
        info.textContent = 'Поиск по любой части пути или названия, без учёта регистра. Ручной ввод доступен.';
        box.appendChild(open); box.appendChild(info); box.appendChild(list); input.parentNode.appendChild(box);
        var rows, loading = false, dismissed = false;
        function draw() {
            if (!document.contains(input) || dismissed) { return; }
            list.textContent = '';
            var query = input.value.toLowerCase(), command = field.indexOf('command_topic') === 0;
            var seen = {};
            var matches = rows.map(function (row) {
                return {row: row, path: field === 'service' ? row.service : command ? (row.command_topic || row.topic) : row.channel};
            }).filter(function (entry) { if (!entry.path || seen[entry.path] || (entry.path + ' ' + entry.row.title).toLowerCase().indexOf(query) < 0) { return false; } seen[entry.path] = true; return true; });
            matches.sort(function (a, b) { return Number(b.row.writable === true) - Number(a.row.writable === true); });
            info.textContent = matches.length ? 'Найдено: ' + matches.length + '. Показаны первые 30.' : 'Совпадений нет. Можно ввести путь вручную.';
            matches.slice(0, 30).forEach(function (entry) {
                var row = entry.row, button = document.createElement('button'); button.type = 'button';
                button.textContent = entry.path + ' · ' + row.title + ' · ' + row.type + ' · ' + row.value + ' ' + row.units +
                    ' · запись: ' + (row.writable === true ? 'да' : row.writable === false ? 'нет' : 'неизвестно') + ' · история: ' + (row.history ? 'да' : 'нет');
                button.onclick = function () {
                    input.value = entry.path; dismissed = true; list.textContent = '';
                    if (select) { select(row); }
                    var event = document.createEvent('Event'); event.initEvent('input', true, true); input.dispatchEvent(event);
                    dismissed = true; list.textContent = '';
                    info.textContent = 'Выбрано. Проверьте значения команд и сохраните черновик.'; changed();
                };
                list.appendChild(button);
            });
        }
        function search() {
            dismissed = false;
            if (rows) { draw(); return; }
            if (loading) { return; }
            loading = true; info.textContent = 'Загрузка MQTT-каналов…';
            fetch(function (error, result) {
                loading = false;
                if (!document.contains(input)) { return; }
                if (error) { info.textContent = 'Не удалось загрузить. Повторите подбор или введите путь вручную.'; return; }
                rows = result.channels; draw();
            });
        }
        input.addEventListener('focus', search); input.addEventListener('input', search); open.onclick = search;
        input.addEventListener('keydown', function (e) { if (e.key === 'Escape') { dismissed = true; list.textContent = ''; } });
    };
}());
