(function () {
    'use strict';
    var root = document.body.getAttribute('data-root');
    var view = document.body.getAttribute('data-view') || 'panels';
    var directory = view === 'rooms' || view === 'screens';
    var api = root + 'api/editor/';
    var model, panel, section, selected, busy, padOpen;
    var previewToken = 0;
    var previewRequest, padRequest, padToken = 0;
    var libraryIndex = {};
    var inspectorMode = "tile", returnFocus, savedScroll = 0;
    var mobile = window.matchMedia("(max-width: 760px)");
    var issue, affectedPanels = [];
    var initialPanel = '';
    if (root === '../') {
        try { initialPanel = decodeURIComponent(location.pathname.split('/').pop()); }
        catch (err) { initialPanel = ''; }
    }
    var operationNames = {
        upgrade_schema:'Переход на схему 4 для всех панелей',
        room_edit:'Изменение комнаты', room_panel:'Назначение комнаты', profile:'Изменение экрана',
        yaml: 'Изменён YAML', simplify_instances: 'Убраны старые ID размещений',
        place_instance: 'Перемещена плитка', move_instances: 'Перенесены плитки',
        update_instances: 'Изменены размеры', remove_instances: 'Убраны плитки',
        remove_element: 'Удалён элемент библиотеки', update_element: 'Изменены свойства элемента', update_binding: 'Изменена привязка', copy_panel: 'Скопирована панель', copy_section: 'Скопирована секция',
        add_instance: 'Добавлен', remove_instance: 'Удалён',
        move_instance: 'Перемещён', update_instance: 'Изменён',
        update_panel: 'Настройки панели', update_section: 'Настройки раздела',
        add_panel: 'Добавлена панель', remove_panel: 'Удалена панель',
        add_section: 'Добавлен раздел', remove_section: 'Удалён раздел', assign_screen: 'Назначен экран'
    };

    function byId(id) { return document.getElementById(id); }

    function node(tag, text) {
        var item = document.createElement(tag);
        item.textContent = text;
        return item;
    }

    function empty(id) {
        var item = byId(id);
        item.textContent = '';
        return item;
    }

    function option(select, value, label) {
        var item = node('option', label);
        item.value = value;
        select.appendChild(item);
    }

    function request(method, path, data, done) {
        var xhr = new XMLHttpRequest();
        xhr.open(method, api + path);
        xhr.timeout = 25000;
        xhr.setRequestHeader('Accept', 'application/json, image/svg+xml');
        if (method === 'POST') {
            xhr.setRequestHeader('Content-Type', 'application/json');
            xhr.setRequestHeader('X-WB-Editor', '1');
        }
        xhr.onload = function () {
            var result = xhr.responseText;
            if ((xhr.getResponseHeader('Content-Type') || '').indexOf('image/svg+xml') < 0) {
                try { result = JSON.parse(result); }
                catch (err) {
                    if (xhr.status >= 200 && xhr.status < 300) {
                        done({message: 'Сервер вернул неожиданный ответ.'});
                        return;
                    }
                    result = {};
                }
            }
            if (xhr.status >= 200 && xhr.status < 300) {
                done(null, result);
            } else {
                done(result.error || {message: xhr.status === 401 || xhr.status === 403 ?
                    'Доступ к редактору отклонён. Проверьте, что вы вошли, и откройте страницу заново.' :
                    'Сервер не смог обработать запрос (HTTP ' + xhr.status + ').'});
            }
        };
        xhr.onerror = function () { done({message: 'Связь с редактором прервалась.'}); };
        xhr.ontimeout = function () { done({message: 'За 25 секунд браузер не получил ответ.'}); };
        xhr.send(data ? JSON.stringify(data) : null);
        return xhr;
    }

    function draftPath(suffix) {
        return 'drafts/' + encodeURIComponent(model.draft_id) + suffix;
    }

    function status(text, failed) {
        var target = byId('status');
        target.className = failed ? 'error' : '';
        target.textContent = text;
        byId('edit-status').textContent = text;
        byId('edit-status').className = failed ? 'error' : '';
    }

    function errorMessage(error) {
        if (error.current) {
            model = error.current;
            selected = null; section = null; closeInspector(true);
            showModel();
        }
        if (error.code === 'base_revision' || error.code === 'draft_unknown') {
            model = null;
            byId('workspace').hidden = true;
            byId('check').disabled = true;
            byId('publish').disabled = true;
            previewToken += 1;
        }
        status(error.message, true);
        markIssue(error);
    }

    function markIssue(error) {
        if (error && !error.id) { return; }
        issue = error;
        var selectedError = issue && issue.id === selected;
        byId('instance-error').hidden = !selectedError;
        byId('instance-error').textContent = selectedError ?
            (issue.field ? issue.field + ' · ' : '') + issue.message : '';
        var list = byId('instances').querySelectorAll('[data-instance]');
        for (var i = 0; i < list.length; i++) {
            var id = list[i].getAttribute('data-instance');
            list[i].className = issue && issue.id === id ? 'invalid' : '';
        }
    }

    function progress() {
        if (!model) { return; }
        if (!model.draft_version) {
            status('Черновик открыт. Пока изменений нет.');
        } else if (model.checked) {
            status('Проверка прошла. Изменения можно опубликовать.');
        } else {
            status('Сохранено в черновике. Изменения ещё не опубликованы.');
        }
        byId('publish').disabled = !model.draft_version;
        byId('check').disabled = false;
    }

    function selectedPanel() { return model.panels[byId('panels').selectedIndex]; }
    function selectedSection() {
        var p = selectedPanel();
        return p && p.sections[byId('sections').selectedIndex];
    }

    function libraryItem(id) {
        return libraryIndex[id];
    }

    var kinds = {ac:'Кондиционер', thermostat:'Термостат', chart:'График', curtain:'Шторы',
        roller:'Рулонная штора', light:'Подсветка', dimmer:'Диммер', switch:'Выключатель',
        value:'Показатель', camera:'Камера', forecast:'Погода', clock:'Часы', scenes:'Сцены',
        scene:'Сцена', header:'Заголовок', link:'Ссылка', fancoil:'Фанкойл', leak:'Протечка',
        valve:'Кран', tv:'Телевизор', today:'Календарь', list:'Список', notification:'Уведомление'};
    function tileName(tile) {
        var entry = tile.element && libraryItem(tile.element);
        var type = tile.type || (entry && entry.type);
        var kind = kinds[type] || type || 'Плитка';
        var title = tile.title || (entry && entry.title);
        return title && title !== kind ? title + ' · ' + kind : kind;
    }

    function label(item) { return item.title + ' · ' + item.id + ' · ' + item.type; }

    function search() {
        var query = byId('search').value.toLowerCase().trim();
        var menu = empty('elements');
        var current = selectedSection();
        model.library.forEach(function (item) {
            var placed = (!model.inline_tiles || model.rooms) && current && current.tiles.some(function (tile) { return tile.element === item.id; });
            if (!placed && label(item).toLowerCase().indexOf(query) >= 0) {
                option(menu, item.id, label(item));
            }
        });
        if (model.inline_tiles) {
            model.panels.forEach(function (p) {
                p.sections.forEach(function (s) {
                    s.tiles.filter(function (tile) { return !tile.element; }).forEach(function (tile) {
                        var name = p.title + ' / ' + s.title + ' · ' + tileName(tile);
                        if (name.toLowerCase().indexOf(query) >= 0) {
                            option(menu, 'copy:' + tile.id, 'Копия · ' + name);
                        }
                    });
                });
            });

        }
        byId('library-title').textContent = 'Добавить плитку из библиотеки';
        byId('custom-id').hidden = !model.inline_tiles || !!model.rooms;
        byId('add').disabled = !menu.options.length;
    }

    function showModel() {
        byId('yaml-open').disabled = false;
        libraryIndex = Object.create(null);
        model.library.forEach(function (item) { libraryIndex[item.id] = item; });
        var menu = empty('panels');
        model.panels.forEach(function (item) { option(menu, item.id, item.title + ' · ' + item.id); });
        if (model.panels.some(function (item) { return item.id === panel; })) {
            menu.value = panel;
        }
        var theme = byId('theme').value;
        var themes = empty('theme');
        option(themes, '', 'Из конфига');
        model.themes.forEach(function (name) { option(themes, name, name); });
        themes.value = theme;
        byId('workspace').hidden = false;
        var hasPanel = model.panels.length > 0;
        byId('upgrade-schema').hidden=directory || !hasPanel || !!model.rooms;
        byId('simplify-ids').hidden=directory || !model.legacy_placements;
        byId('profiles').hidden=!directory || !hasPanel || !model.rooms;
        byId('panel-room').hidden=directory || !model.rooms || !hasPanel;
        byId('directory-help').hidden=!directory || !!(hasPanel && model.rooms);
        byId('rooms-view').hidden=view!=='rooms';
        byId('screens-view').hidden=view!=='screens';
        ['.components', '.preview', '.inspector'].forEach(function (selector) {
            document.querySelector(selector).hidden = !hasPanel;
        });
        ['section-management', 'assign-screen', 'remove-panel', 'copy-panel', 'panel-settings'].forEach(function (id) {
            byId(id).hidden = !hasPanel || (id==='assign-screen' && !!model.rooms);
        });
        if (!hasPanel) {
            empty('sections'); empty('sources'); byId('section-settings').hidden = true;
            byId('structure').open = true;
        }
        var screens = empty('screen-names');
        (model.screens || []).forEach(function (screen) { if (screen.name) { option(screens, screen.name, screen.panel); } });
        showPanel();
        progress();
    }

    function profiles(current) {
        if(!model.rooms) return;
        var rooms=empty('room-menu'), assigned=empty('room-panel'), screens=empty('screen-menu');
        var start=empty('screen-start'), themeMenu=empty('screen-theme'), choices=empty('context-rooms');
        option(rooms,'','Новая комната');
        option(assigned,'','Без комнаты');
        option(screens,'','Новый экран');
        option(themeMenu,'','Из панели');
        model.themes.concat(['auto']).forEach(function(t){option(themeMenu,t,t);});
        model.panels.forEach(function(p){option(start,p.id,p.title+' · '+p.id);});
        model.rooms.forEach(function(r){
            option(rooms,r.id,r.fields.title+' · '+r.id);
            option(assigned,r.id,r.fields.title+' · '+r.id);
            option(choices,r.id,r.fields.title);
        });
        assigned.value=current.room||'';
        function screenTitle(s,i) {
            return s.fields.title || (s.fields.type==='browser'?'Браузер':'Экран')+' № '+(i+1);
        }
        model.profiles.forEach(function(s,i){option(screens,s.id,screenTitle(s,i));});
        function cards(listId, items, menu, name, subtitle, create, formId) {
            var host=empty(listId);
            byId(formId).hidden=true;
            function open(id){
                menu.value=id;
                menu.onchange();
                byId(formId).hidden=false;
                byId(formId).scrollIntoView({block:'start'});
            }
            if(!items.length)host.appendChild(node('p',listId==='room-list'?'Комнат пока нет.':'Экраны пока не настроены.'));
            items.forEach(function(item,i){
                var b=node('button','');
                b.type='button';
                b.appendChild(node('strong',name(item,i)));
                b.appendChild(node('span',subtitle(item)));
                b.onclick=function(){open(item.id);};
                host.appendChild(b);
            });
            byId(create).onclick=function(){open('');};
        }
        if(view==='rooms')cards('room-list',model.rooms,rooms,function(r){return r.fields.title;},function(r){
            var linked=model.panels.filter(function(p){return p.room===r.id;}).map(function(p){return p.title;});
            var count=model.profiles.filter(function(s){return (s.fields.rooms||[]).indexOf(r.id)>=0;}).length;
            return (r.fields.floor!=null?'Этаж '+r.fields.floor+' · ':'')+(linked.length?linked.join(', '):'Без панели')+' · экранов '+count;
        },'create-room','room-form');
        if(view==='screens')cards('profile-list',model.profiles,screens,screenTitle,function(s){
            var page=model.panels.filter(function(p){return p.id===s.fields.panel;})[0];
            return (s.fields.type==='browser'?'Браузер':'ESP32')+' · '+(page?page.title:s.fields.panel);
        },'create-screen','screen-form');
        function lookup(rows,id){return (rows.filter(function(r){return r.id===id;})[0]||{}).fields||{};}
        function save(op){
            op.section=null;op.panel=op.panel||current.id;
            changeStructure(op);
        }
        byId('room-assign').onclick=function(){save({op:'room_panel',room:assigned.value});};
        rooms.onchange=function(){
            var f=lookup(model.rooms,rooms.value);
            byId('room-id').value=rooms.value;
            byId('room-id').readOnly=!!rooms.value;
            byId('room-delete').hidden=!rooms.value;
            ['title','floor','icon','order','aliases','lights','sensors','groups'].forEach(function(k){
                var v=f[k];
                byId('room-'+k).value=v==null?'':Array.isArray(v)?v.join(', '):(k==='sensors'||k==='groups')?JSON.stringify(v):v;
            });
        };
        rooms.onchange();
        function list(v){return v.split(',').map(function(x){return x.trim();}).filter(Boolean);}
        byId('room-delete').onclick=function(){
            if(rooms.value && window.confirm('Удалить комнату из черновика?')) save({op:'room_edit',room:rooms.value,fields:{}});
        };
        byId('room-form').onsubmit=function(e){
            e.preventDefault();
            var fields={title:byId('room-title').value.trim()};
            ['floor','icon','order','aliases','lights','sensors','groups'].forEach(function(k){
                var v=byId('room-'+k).value.trim();
                var original=lookup(model.rooms,rooms.value)[k];
                if(v) fields[k]=String(original)===v && typeof original==='number'?original:
                    k==='order'?Number(v):k==='aliases'||k==='lights'?list(v):v;
            });
            if(fields.groups){
                try{fields.groups=JSON.parse(fields.groups);}
                catch(err){byId('structure-status').textContent='Проверьте JSON групп';return;}
            }
            if(fields.sensors){
                try{fields.sensors=JSON.parse(fields.sensors);}
                catch(err){byId('structure-status').textContent='Проверьте JSON датчиков';return;}
            }
            save({op:'room_edit',room:byId('room-id').value.trim(),fields:fields});
        };
        var mode=byId('screen-mode'), identity=byId('screen-id');
        mode.onchange=function(){
            identity.readOnly=!!screens.value && mode.value==='save';
            var browser=byId('screen-type').value==='browser';
            identity.value=identity.readOnly?screens.value:browser?model.next_browser||'':'';
            identity.parentNode.hidden=browser;
        };
        byId('screen-type').onchange=mode.onchange;
        var prefs=['title','theme','lang','cols','lite','saver','notifications','voice'];
        screens.onchange=function(){
            var f=lookup(model.profiles,screens.value);
            mode.value='save';mode.disabled=!screens.value;mode.onchange();
            start.value=f.panel||current.id;
            byId('screen-caps').textContent=f.capabilities?'Возможности · '+JSON.stringify(f.capabilities):'Стандартное представление';
            byId('screen-type').value=f.type||'browser';mode.onchange();
            byId('screen-rooms').value=(f.rooms||[]).join(', ');
            prefs.forEach(function(k){byId('screen-'+k).value=f[k]==null?'':String(f[k]);});
        };
        screens.onchange();
        byId('context-add').onclick=function(){
            var field=byId('screen-rooms'), values=list(field.value);
            if(choices.value && values.indexOf(choices.value)<0) values.push(choices.value);
            field.value=values.join(', ');
        };
        byId('screen-form').onsubmit=function(e){
            e.preventDefault();
            var fields={type:byId('screen-type').value,rooms:list(byId('screen-rooms').value)};
            prefs.forEach(function(k){
                var val=byId('screen-'+k).value.trim();
                fields[k]=!val?null:k==='cols'||k==='saver'?Number(val):
                    ['voice','notifications','lite'].indexOf(k)>=0?val==='true':val;
            });
            if(mode.value==='replace'&&!window.confirm('После публикации отключить старую привязку?'))return;
            save({op:'profile',panel:start.value,screen:identity.value.trim(),fields:fields,mode:mode.value,source:screens.value});
        };
    }

    function showPanel() {
        var current = selectedPanel();
        if (!current) { return; }
        panel = current.id;
        profiles(current);
        if(directory){remember();return;}
        var assigned = (model.screens || []).filter(function (screen) { return screen.panel === panel; });
        byId('screen-list').textContent = 'Назначенные экраны: ' + (assigned.map(function (screen) { return screen.name || 'Имя скрыто'; }).join(', ') || 'нет явных назначений');
        var menu = empty('sections');
        menu.hidden = document.querySelector('label[for="sections"]').hidden =
            current.sections.length===1 && current.sections[0].section==null;
        current.sections.forEach(function (item, index) {
            option(menu, index, item.title + (item.readonly ? ' · только чтение' : ''));
            if (item.section === section) { menu.selectedIndex = index; }
        });
        showSection();
    }

    function currentTile() {
        var current = selectedSection();
        return current && current.tiles.filter(function (item) { return item.id === selected; })[0];
    }

    function showSection(keepPreview) {
        var current = selectedSection();
        var sources = empty('sources');
        empty('instances');
        byId('remove-section').disabled = !current || current.section == null;
        byId('copy-section').disabled = !current || current.section == null;
        byId('section-settings').hidden = !current || current.section == null || !current.settings;
        byId('library').hidden = !current || current.readonly;
        if (current) {
            section = current.section;
            if (current.outside_sections) {
                sources.appendChild(node('p', 'Этот список расположен вне разделов и показан отдельным предпросмотром. Рабочая панель отображает разделы.'));
            }
            (current.sources || []).forEach(function (name) {
                var p = node('p', 'Источник · ');
                var a = node('a', name);
                a.href = root + 'editor/' + encodeURIComponent(name);
                a.onclick = function (event) {
                    event.preventDefault();
                    if (busy || !leaveEdits()) { return; }
                    closeInspector(true); inspectorMode = 'tile';
                    byId('preview-image').hidden = true;
                    byId('panels').value = name;
                    panel = name;
                    selected = null;
                    section = null;
                    showPanel();
                };
                p.appendChild(a);
                sources.appendChild(p);
            });
            if (current.readonly && !sources.childNodes.length) {
                sources.appendChild(node('p', 'Раздел доступен только для чтения.'));
            }
            syncInstances();
        }
        remember();
        showInstance();
        markIssue(issue);
        search();
        if (!keepPreview) refreshPreview();
    }

    var moving = null;
    function syncInstances() {
        var current = selectedSection();
        var list = byId('instances');
        var existing = {};
        Array.prototype.forEach.call(list.children, function (li) { existing[li.getAttribute('data-instance')] = li; });
        (current ? current.tiles : []).forEach(function (tile, index) {
            var li = existing[tile.id];
            var item = tile.element && libraryItem(tile.element);
            var title = tileName(tile);
            if (!li) {
                li = node('li', '');
                li.setAttribute('data-instance', tile.id);
                var row = node('div', '');
                row.className = 'instance-row';
                var select = node('button', '');
                select.type = 'button';
                select.onclick = function () {
                    if (busy || !leaveEdits()) { return; }
                    selected = tile.id;
                    remember();
                    padOpen = false;
                    syncInstances();
                    inspectorMode = 'tile';
                    showInstance();
                    markIssue(issue);
                    if (byId('map-edit').checked && !byId('map-edit').disabled) {
                        picked=[tile.id];
                        mapKey=JSON.stringify([model.draft_id,panel,section,model.draft_version]);
                        refreshPreview();
                    }
                };
                row.appendChild(select);
                ['up', 'down'].forEach(function (direction) {
                    var arrow = node('button', direction === 'up' ? '↑' : '↓');
                    arrow.type = 'button';
                    arrow.setAttribute('data-direction', direction);
                    arrow.onclick = function () { if (!leaveEdits()) return; operate('move_instance', {id: tile.id, direction: direction}); };
                    row.appendChild(arrow);
                });
                li.appendChild(row);
                var edit = node('button','Размер и подпись');
                edit.type = 'button';
                edit.className = 'row-placement';
                edit.onclick = function(){openInspector(this);};
                li.appendChild(edit);
            }
            li.draggable = !current.readonly;
            li.ondragstart = function (e) {
                if (busy || current.readonly || !leaveEdits()) { e.preventDefault(); return; }
                moving = {id:tile.id, panel:panel, section:section, version:model.draft_version};
                e.dataTransfer.setData('text/plain', tile.id);
            };
            li.ondragend = function () { moving = null; };
            li.ondragover = function (e) { if (moving && !current.readonly) e.preventDefault(); };
            li.ondrop = function (e) {
                e.preventDefault();
                var src = moving; moving = null;
                if (!src || src.panel !== panel || src.section !== section || src.version !== model.draft_version ||
                    current.readonly || src.id === tile.id) return;
                operate('place_instance', {id:src.id, index:index});
            };
            var buttons = li.querySelectorAll('button');
            buttons[0].textContent = title;
            buttons[0].setAttribute('aria-pressed', String(selected === tile.id));
            buttons[3].hidden = selected !== tile.id;
            buttons[1].disabled = current.readonly || index === 0;
            buttons[2].disabled = current.readonly || index === current.tiles.length - 1;
            buttons[1].setAttribute('aria-label', 'Поднять ' + title);
            buttons[2].setAttribute('aria-label', 'Опустить ' + title);
            if (list.children[index] !== li) { list.insertBefore(li, list.children[index] || null); }
            delete existing[tile.id];
        });
        Object.keys(existing).forEach(function (id) { list.removeChild(existing[id]); });
    }

    function dirtyTile() {
        var tile = currentTile();
        if (inspectorMode !== 'tile' || !tile) { return false; }
        if (!byId('local-view').hidden && ['icon','template'].some(function(k){
            return byId('tile-'+k).value !== (tile[k]||'');
        })) return true;
        return byId('title').value !== (tile.title || '') ||
            byId('width').value !== (tile.w == null ? '' : String(tile.w)) ||
            byId('height').value !== (tile.h == null ? '' : String(tile.h));
    }

    function leaveEdits() {
        return !(dirtyBinding() || dirtyTile() || (inspectorMode !== 'tile' && settingsDirty())) || window.confirm('Не сохранять введённые изменения?');
    }

    function openInspector(trigger) {
        returnFocus = trigger || document.activeElement;
        if (!mobile.matches) { return; }
        if (!byId('inspector').classList.contains('open')) {
            savedScroll = window.pageYOffset;
            document.body.style.position = 'fixed';
            document.body.style.top = '-' + savedScroll + 'px';
            document.body.style.width = '100%';
        }
        byId('inspector').classList.add('open');
        byId('inspector').setAttribute('role', 'dialog');
        byId('inspector').setAttribute('aria-modal', 'true');
        byId('inspector-backdrop').hidden = false;
        byId('inspector').focus({preventScroll: true});
    }

    function closeInspector(force) {
        if (!force && (busy || !leaveEdits())) { return; }
        var wasOpen = byId('inspector').classList.contains('open');
        byId('inspector').classList.remove('open');
        byId('inspector').removeAttribute('role');
        byId('inspector').removeAttribute('aria-modal');
        byId('inspector-backdrop').hidden = true;
        document.body.style.position = '';
        document.body.style.top = '';
        document.body.style.width = '';
        if (wasOpen) {
            window.scrollTo(0, savedScroll);
            if (returnFocus && document.contains(returnFocus)) { returnFocus.focus({preventScroll: true}); }
        }
        if (!force) {
            if (inspectorMode === 'tile') { showInstance(); }
            else { showSettings(inspectorMode); }
        }
    }

    byId('close-inspector').onclick = function () { closeInspector(false); };
    byId('inspector-backdrop').onclick = function () { closeInspector(false); };
    mobile.addListener(function () { if (!mobile.matches) { closeInspector(true); } });
    byId('inspector').onkeydown = function (event) {
        if (!mobile.matches || !byId('inspector').classList.contains('open')) { return; }
        if (event.key === 'Escape') { event.preventDefault(); closeInspector(false); }
        if (event.key === 'Tab') {
            var controls = Array.prototype.filter.call(byId('inspector').querySelectorAll('button, input, select'), function (el) { return !el.disabled && el.getClientRects().length; });
            var first = controls[0], last = controls[controls.length - 1];
            if (event.shiftKey && (document.activeElement === first || document.activeElement === byId('inspector'))) { event.preventDefault(); last.focus(); }
            else if (!event.shiftKey && (document.activeElement === last || document.activeElement === byId('inspector'))) { event.preventDefault(); first.focus(); }
        }
    };

    function syncSize() {
        var input = byId(byId('resize-axis').value);
        byId('tile-resize').value = Number(input.value || input.placeholder) || 1;
    }
    byId('resize-axis').onchange = syncSize;
    byId('width').addEventListener('input', syncSize);
    byId('height').addEventListener('input', syncSize);
    byId('tile-resize').oninput = function () {
        var input = byId(byId('resize-axis').value);
        if (!input.disabled) { input.value = this.value; input.dispatchEvent(new Event('input', {bubbles:true})); }
    };

    function showInstance() {
        if (inspectorMode !== 'tile') { return; }
        byId('inspector-title').textContent = 'Размещение плитки';
        byId('settings-form').hidden = true;
        var current = selectedSection();
        var tile = currentTile();
        byId('placement').hidden = !tile;
        showBinding(tile);
        byId('selection-empty').hidden = !!tile;
        byId('instance-error').hidden = true;
        padToken += 1;
        if (padRequest) { padRequest.abort(); }
        byId('pad-status').textContent = '';
        byId('pad-image').hidden = true;
        if (!tile) {
            padOpen = false;
            return;
        }
        var element = tile.element ? libraryItem(tile.element) : tile;
        var link = byId('tile-library');
        link.hidden = !tile.element;
        if (tile.element) link.href = root+'editor/library?element='+encodeURIComponent(tile.element);
        link.onclick = byId('library-link').onclick;
        byId('identity').textContent = '№ ' + (selectedSection().tiles.indexOf(tile)+1) + ' · ' + tileName(tile)
            + (tile.element && tile.element !== element.title ? ' · ' + tile.element : '');
        byId('width').value = tile.w == null ? '' : tile.w;
        byId('height').value = tile.h == null ? '' : tile.h;
        byId('width').placeholder = element.w == null ? 'Авто' : String(element.w);
        byId('height').placeholder = element.h == null ? 'Авто' : String(element.h);
        syncSize();
        byId('local-view').hidden=!(model.rooms && tile.element);
        var views=empty('known-views');
        option(views,'standard','Стандартный вид');
        model.library.forEach(function(entry){
            if(entry.type===element.type) (entry.properties||[]).forEach(function(field){
                if(field.key==='template' && field.value) option(views,field.value,entry.title);
            });
        });
        ['icon','template'].forEach(function(k){byId('tile-'+k).value=tile[k]||'';});
        byId('title').value = tile.title || '';
        byId('title').placeholder = tile.title_protected ? 'Защищённое название' : (element.title || element.type);
        byId('inherit-title').hidden = !tile.title_protected;
        byId('pad-capability').textContent = element.pad ? 'У типа есть полноэкранный пульт.' : 'У типа нет собственного пульта.';
        byId('pad').hidden = !element.pad;
        byId('pad').textContent = padOpen ? 'Скрыть пульт' : 'Показать пульт';
    }

    function showBinding(tile) {
        var form = byId('binding-form');
        var item = tile && (tile.element ? libraryItem(tile.element) : tile);
        var binding = item && item.binding;
        byId('binding-options').hidden = !binding;
        byId('binding-options').open = !!binding && !tile.element;
        form.hidden = !binding;
        var fields = empty('binding-fields');
        if (!binding) { return; }
        byId('binding-title').textContent = tile.element ? 'Общая привязка элемента' : 'Привязка этой плитки';
        byId('binding-scope').textContent = binding.readonly ? binding.reason :
            (tile.element ? 'Изменится во всех размещениях элемента ' + tile.element + '. ' : 'Изменится только эта плитка. ') +
            'Затронутые панели: ' + (item.affected_panels || [panel]).join(', ');
        byId('save-binding').hidden = !!binding.readonly;
        (binding.fields || []).forEach(function (field) {
            var label = node('label', field.label);
            var input = node('input', '');
            input.type = 'text'; input.maxLength = 512;
            input.setAttribute('data-binding', field.name);
            input.setAttribute('data-initial', field.value);
            input.value = field.value; input.disabled = !!field.protected;
            input.placeholder = field.protected ? 'Защищённое значение — оставьте пустым, чтобы сохранить' : '';
            label.appendChild(input); fields.appendChild(label);
        });
        Array.prototype.forEach.call(fields.querySelectorAll('input'), function (input) {
            var name = input.getAttribute('data-binding');
            if (name === 'source') { return; }
            window.WBTopicPicker(input, name, function (done) { window.WBTopicLoad(draftPath('/topics') + ':' + model.draft_version, function (next) { request('GET', draftPath('/topics'), null, next); }, done); },
                function () { byId('edit-status').textContent = 'Есть несохранённые изменения привязки.'; }, null, item.type);
        });
    }

    function dirtyBinding() {
        return !byId('binding-form').hidden && Array.prototype.some.call(byId('binding-fields').querySelectorAll('input'), function (input) {
            return input.value !== input.getAttribute('data-initial');
        });
    }

    byId('binding-form').onsubmit = function (event) {
        event.preventDefault();
        if (!model || busy || !currentTile()) { return; }
        if (dirtyTile() && !window.confirm('Не сохранять введённые размеры и название?')) { return; }
        var fields = {};
        Array.prototype.forEach.call(byId('binding-fields').querySelectorAll('input'), function (input) {
            if (input.value !== input.getAttribute('data-initial')) { fields[input.getAttribute('data-binding')] = input.value; }
        });
        if (!Object.keys(fields).length) { status('Привязка не изменилась.'); return; }
        invalidatePreview();
        run('POST', draftPath('/operation'), {draft_version: model.draft_version,
            operation: {op: 'update_binding', panel: panel, section: section, id: selected, fields: fields}}, function (result) {
            model = result; issue = null; affectedPanels = [];
            empty('details').hidden = true;
            showModel();
        });
    };

    var settingsInitial = {};

    function rememberSettings() {
        settingsInitial = {};
        Array.prototype.forEach.call(byId('settings-form').querySelectorAll('[data-setting]'), function (el) {
            settingsInitial[el.getAttribute('data-setting')] = el.value;
        });
    }

    function settingsDirty() {
        return Array.prototype.some.call(byId('settings-form').querySelectorAll('[data-setting]'), function (el) {
            return el.value !== settingsInitial[el.getAttribute('data-setting')];
        });
    }

    function showSettings(mode) {
        byId('binding-options').hidden = byId('binding-form').hidden = true;
        inspectorMode = mode;
        padOpen = false;
        refreshPad();
        byId('placement').hidden = true;
        byId('selection-empty').hidden = true;
        byId('inspector-title').textContent = mode === 'panel' ? 'Настройки панели' : 'Настройки раздела';
        var form = empty('settings-form');
        form.hidden = false;
        var values = (mode === 'panel' ? selectedPanel() : selectedSection()).settings || {};
        function field(key, title, choices, type) {
            var label = node('label', title);
            var control = node(choices ? 'select' : 'input', '');
            control.id = 'setting-' + key;
            control.setAttribute('data-setting', key);
            if (choices) { choices.forEach(function (choice) { option(control, choice[0], choice[1]); }); }
            else { control.type = type || 'text'; }
            var value = values[key] == null ? '' : String(values[key]);
            control.value = value;
            if (choices && control.value !== value) { option(control, value, value); control.value = value; }
            label.appendChild(control);
            form.appendChild(label);
            return control;
        }
        field('title', 'Название').maxLength = 512;
        var booleanChoices = [['', 'Наследовать'], ['true', 'Да'], ['false', 'Нет']];
        if (mode === 'panel') {
            field('hidden', 'Скрыть из списка панелей', booleanChoices);
            var cols = field('cols', 'Колонки (пусто — из общих настроек)', null, 'number');
            cols.min = '1'; cols.max = '12'; cols.step = '1';
            field('theme', 'Тема панели', [['', 'Из общих настроек']].concat(model.themes.map(function (name) { return [name, name]; })));
            field('tabs', 'Вкладки разделов', booleanChoices);
            field('accordion', 'Сворачиваемые разделы', booleanChoices);
            field('voice_button', 'Микрофон справа внизу (нужен Voice)', booleanChoices);
            field('swipe', 'Перелистывание на ESP32', booleanChoices);
            field('pad_close', 'Закрытие пульта при бездействии (например, 30s или 2m)');
        }
        var saver = values.screensaver;
        var saverMode = saver == null ? '' : (saver === 0 || saver === 'none' || (typeof saver === 'object' && (saver.after === 0 || saver.after === 'none')) ? 'off' : 'on');
        var choices = mode === 'panel' ? [['', 'Из общих настроек'], ['off', 'Выключена'], ['on', 'Свои настройки']] :
            [['', 'Обычный раздел'], ['off', 'Служебный раздел без автопоказа'], ['on', 'Раздел заставки ESP32']];
        var saverSelect = field('saver_mode', mode === 'panel' ? 'Браузерная заставка' : 'Назначение раздела', choices);
        saverSelect.value = saverMode;
        var after = field('saver_after', mode === 'panel' ? 'Бездействие до заставки (например, 1m)' : 'Интервал заставки ESP32 (например, 30s)');
        after.value = saver && typeof saver === 'object' ? (saver.after == null ? '' : String(saver.after)) : (saverMode === 'on' ? String(saver) : '');
        var destination;
        if (mode === 'panel') {
            destination = field('saver_panel', 'Панель заставки', [['', 'Не переопределять панель']].concat(model.panels.filter(function (p) { return p.id !== panel; }).map(function (p) { return [p.id, p.title + ' · ' + p.id]; })));
            destination.value = saver && typeof saver === 'object' ? (saver.panel || '') : '';
            if (saver && typeof saver === 'object' && saver.panel && !destination.value) { option(destination, saver.panel, saver.panel); destination.value = saver.panel; }
        }
        function saverFields() {
            after.parentNode.hidden = saverSelect.value !== 'on';
            after.required = saverSelect.value === 'on';
            if (destination) { destination.parentNode.hidden = saverSelect.value !== 'on'; }
        }
        saverSelect.onchange = saverFields;
        saverFields();
        form.appendChild(node('p', mode === 'panel' ? 'Эти настройки сохраняются в конфигурации панели. Тема и колонки над предпросмотром меняют только просмотр.' :
            'Служебные разделы не входят в обычные вкладки ESP32. Сейчас первый положительный интервал задаёт и запуск, и смену разделов заставки.'));
        var submit = node('button', 'Сохранить в черновике');
        submit.type = 'submit';
        form.appendChild(submit);
        rememberSettings();
    }

    ['panel', 'section'].forEach(function (mode) {
        byId(mode + '-settings').onclick = function () {
            if (busy || !leaveEdits()) { return; }
            showSettings(mode);
            openInspector(this);
        };
    });

    byId('settings-form').onsubmit = function (event) {
        event.preventDefault();
        var fields = {};
        var controls = {};
        Array.prototype.forEach.call(this.querySelectorAll('[data-setting]'), function (el) {
            var key = el.getAttribute('data-setting');
            controls[key] = el.value;
            if (key.indexOf('saver_') === 0 || el.value === settingsInitial[key]) { return; }
            fields[key] = el.value === '' ? null : (key === 'cols' ? Number(el.value) :
                (['hidden', 'tabs', 'accordion', 'swipe', 'voice_button'].indexOf(key) >= 0 ? el.value === 'true' : el.value));
        });
        var saverChanged = ['saver_mode', 'saver_after', 'saver_panel'].some(function (key) { return controls[key] !== settingsInitial[key]; });
        if (saverChanged) {
            if (controls.saver_mode === '') { fields.screensaver = null; }
            else if (controls.saver_mode === 'off') { fields.screensaver = 0; }
            else if (inspectorMode === 'section') { fields.screensaver = controls.saver_after; }
            else {
                fields.screensaver = {after: controls.saver_after};
                if (controls.saver_panel !== settingsInitial.saver_panel) { fields.screensaver.panel = controls.saver_panel || null; }
            }
        }
        if (Object.keys(fields).length) { operate('update_' + inspectorMode, {fields: fields}); }
        else { status('Настройки не изменились.'); }
    };

    function showTileList(target, current, visited) {
        if (!current || visited.indexOf(current.id) >= 0) { return; }
        var branch = visited.concat(current.id);
        current.sections.forEach(function (part) {
            if (part.tiles.length) {
                target.appendChild(node('strong', current.title + ' · ' + part.title));
                var list = node('div', '');
                var cols = Math.max(1, Math.min(12, Number(byId('cols').value) || selectedPanel().cols || 4));
                list.className = 'layout-grid';
                list.style.gridTemplateColumns = 'repeat(' + (2 * cols) + ', minmax(0, 1fr))';
                part.tiles.forEach(function (tile) {
                    var item = tile.element && libraryItem(tile.element);
                    var cell = node('div', tileName(tile));
                    cell.style.gridColumn = 'span ' + Math.min(cols * 2, Math.max(1, Math.round(2 * (tile.w || (item && item.w) || 1))));
                    cell.style.gridRow = 'span ' + Math.max(1, Math.round(2 * (tile.h || (item && item.h) || 1)));
                    list.appendChild(cell);
                });
                target.appendChild(list);
            }
            (part.sources || []).forEach(function (source) {
                var panelSource = model.panels.filter(function (entry) { return entry.id === source; })[0];
                showTileList(target, panelSource, branch);
            });
        });
    }

    function invalidatePreview() {
        previewToken += 1;
        padToken += 1;
        if (previewRequest) { previewRequest.abort(); }
        if (padRequest) { padRequest.abort(); }
    }

    function image(path, id, message, token) {
        var target = byId(id);
        var feedback = byId(message);
        var isPanel = id === 'preview-image';
        var esp = isPanel && byId('preview-renderer').value === 'esp';
        feedback.textContent = esp ? 'Симулятор ESP32…' : 'Загрузка SVG…';
        if (isPanel && (esp || target.dataset.renderer === 'esp')) { target.hidden = true; byId('layout').hidden = false; }
        return request('GET', draftPath(path), null, function (error, svg) {
            if (!window.document || token !== (isPanel ? previewToken : padToken)) { return; }
            var frame = esp && svg;
            var mapped = isPanel && !esp && svg && typeof svg === 'object' ? svg : null;
            if (mapped) { svg = mapped.svg; }
            if (esp) { svg = frame && frame.png; }
            if (error || typeof svg !== 'string') {
                feedback.textContent = 'Предпросмотр: ' + (error ? error.message : 'Получен некорректный SVG');
                if (isPanel) {
                    byId('refresh-preview').hidden = false;
                    byId('layout').hidden = !target.hidden;
                }
                if (error) { markIssue(error); }
                return;
            }
            if (!isPanel && !padOpen) { return; }
            var warning = esp ? 'ESP32 · 480×480 · страница ' + (frame.page + 1) + ' из ' + frame.pages + ' · без показаний' : '';
            if (isPanel && byId('preview-renderer').value === 'v2') {
                try {
                    if (!v2Supported()) { throw new Error('SVG'); }
                    var root = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
                    if (root.localName !== 'svg') { throw new Error('SVG'); }
                    // Как в панели, но без bind. Итог остаётся изолированным в img.
                    svg = new XMLSerializer().serializeToString(v2Panel(root, {interactive:false}));
                } catch (failure) {
                    byId('preview-renderer').value = 'v1';
                    warning = 'V2 недоступна в этом браузере. Показана V1.';
                }
            }
            // Decode away from the document: the previous preview keeps its height until ready.
            var ready = new Image();
            ready.onload = function () {
                if (!window.document || token !== (isPanel ? previewToken : padToken)) { return; }
                target.dataset.renderer = esp ? 'esp' : 'svg';
                target.src = ready.src;
                target.hidden = false;
                if (isPanel) { byId('layout').hidden = true; byId('refresh-preview').hidden = true; }
                feedback.textContent = warning;
                if (isPanel && mapped && mapped.draft_version === model.draft_version) {
                    var doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
                    var view = doc.documentElement.getAttribute('viewBox').trim().split(/[ ,]+/).map(Number);
                    drawMap(mapped.regions, view, token);
                }
            };
            ready.onerror = function () {
                if (!window.document || token !== (isPanel ? previewToken : padToken)) { return; }
                feedback.textContent = 'Не удалось показать SVG.';
                if (isPanel) { byId('refresh-preview').hidden = false; }
            };
            ready.src = esp ? 'data:image/png;base64,' + svg : 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
        });
    }

    function previewQuery() {
        var query = '?draft_version=' + model.draft_version + '&theme=' + encodeURIComponent(byId('theme').value);
        var cols = byId('cols');
        if (cols.value && !cols.validity.valid) {
            byId('preview-status').textContent = 'Введите целое число колонок от 1 до 12.';
            return null;
        }
        if (cols.value) { query += '&cols=' + encodeURIComponent(cols.value); }
        return query;
    }

    function refreshPreview() {
        if(directory)return;
        if (!model || !selectedPanel() || busy) { return; }
        var query = previewQuery();
        if (!query) { return; }
        var current = selectedSection();
        if (current && current.outside_sections) { query += '&root_tiles=1'; }
        var layout = empty('layout');
        layout.hidden = !byId('preview-image').hidden;
        layout.appendChild(node('h3', 'Схема плиток'));
        showTileList(layout, selectedPanel(), []);
        if (previewRequest) { previewRequest.abort(); }
        var esp = byId('preview-renderer').value === 'esp';
        byId('esp-page-label').hidden = !esp;
        if(cancelMap)cancelMap();
        empty('map-layer');
        byId('map-edit').disabled = esp;
        var editing = !esp && byId('map-edit').checked;
        byId('multi-label').hidden = byId('map-tools').hidden = !editing;
        byId('map-selection').hidden = true;
        byId('map-note').textContent = '';
        byId('map-frame').classList.toggle('editing', editing);
        if (byId('preview-renderer').value === 'v2') { query += '&json=1'; }
        if (editing) { query += '&regions=1'; }
        var suffix = esp ? '.esp' + query + '&page=' + (Number(byId('esp-page').value) - 1) : '.svg' + query + '&mode=list';
        previewRequest = image('/preview/' + encodeURIComponent(panel) + suffix,
                               'preview-image', 'preview-status', ++previewToken);
    }

    var picked = [], mapKey, cancelMap;
    window.addEventListener('resize',function(){if(cancelMap)cancelMap();});
    document.addEventListener('visibilitychange',function(){if(document.hidden && cancelMap)cancelMap();});
    document.addEventListener('pointerdown',function(e){if(cancelMap && !e.isPrimary)cancelMap();},true);
    function draftChange(command, op) {
        if (!model || busy || !leaveEdits()) return;
        var payload = {draft_version:model.draft_version};
        if(op) payload.operation = op;
        run('POST', draftPath('/'+command), payload, function(next){
            invalidatePreview(); closeInspector(true);
            if(op && op.destination) {
                panel = op.destination.panel; section = op.destination.section;
                selected = next.id_map && next.id_map[op.ids[0]];
            } else if(!op || op.op === 'remove_instances') selected = null;
            model = next; issue = null; padOpen = false;
            if(op && (op.op==='update_instance'||op.op==='update_instances')){
                picked = op.ids || [op.id];mapKey=JSON.stringify([model.draft_id,panel,section,model.draft_version]);
            }else picked=[];
            empty('details').hidden = true; showModel(); remember();
            status(next.undo_limited ? 'Черновик обновлён. Превышен лимит истории, отмена недоступна.' : 'Черновик обновлён');
        });
    }
    function groupChange(kind, extra) {
        if(mapKey!==JSON.stringify([model.draft_id,panel,section,model.draft_version]))return;
        if(!picked.length) { byId('map-note').textContent = 'Сначала выберите плитку'; return; }
        var op = {op:kind,panel:panel,section:section,ids:picked.slice()};
        Object.keys(extra).forEach(function(k){op[k]=extra[k];});
        draftChange('operation',op);
    }
    byId('draft-undo').onclick = function(){draftChange('undo');};
    byId('draft-redo').onclick = function(){draftChange('redo');};
    document.addEventListener('keydown',function(e){
        if(e.key==='Escape' && cancelMap){cancelMap();return;}
        if(!model || busy || !(e.ctrlKey || e.metaKey) || e.altKey ||
           /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable) return;
        var key = String(e.key).toLowerCase();
        if(key==='z' || key==='y'){
            e.preventDefault();draftChange(key==='y'||e.shiftKey?'redo':'undo');
        }
    });
    byId('map-edit').onchange = byId('map-multi').onchange = function(){
        if (!byId('map-edit').checked) byId('map-multi').checked=false;
        picked=[];refreshPreview();
    };
    function transfer(open) {
        byId('map-destination').hidden = !open;
        byId('map-transfer').setAttribute('aria-expanded', String(open));
    }
    byId('map-transfer').onclick = function(){transfer(byId('map-destination').hidden);};
    byId('map-properties').onclick = function(){
        if(busy || picked.length !== 1) return;
        selected = picked[0]; inspectorMode = 'tile'; showInstance();
        if(mobile.matches) openInspector(this); else byId('width').focus();
    };
    byId('map-delete').onclick = function(){
        if(picked.length && window.confirm('Убрать из раздела плитки ('+picked.length+')?')) groupChange('remove_instances',{});
    };
    byId('map-move').onclick = function(){
        if(!picked.length || !byId('map-to').value) return;
        var dest = JSON.parse(byId('map-to').value);
        if(dest.panel!==panel && !window.confirm('Перенести в другую панель? У встроенных плиток изменится адрес MCP.'))return;
        groupChange('move_instances',{destination:dest});
    };
    function drawMap(regions, view, token){
        var layer=empty('map-layer'), menu=empty('map-to'), note=byId('map-note');
        if(!view[2] || !view[3])return;
        var key=JSON.stringify([model.draft_id,panel,section,model.draft_version]);
        if(mapKey!==key) picked=[];
        mapKey=key;
        model.panels.forEach(function(p){
            p.sections.forEach(function(s){
                if(!s.readonly)option(menu,JSON.stringify({panel:p.id,section:s.section,before:null}),p.title+' · '+p.id+(s.section==null?'':' / '+s.title+' №'+(s.section+1)));
            });
        });
        var boxes=[];
        function position(n,x,y){
            n.style.left=100*(x-view[0])/view[2]+'%';n.style.top=100*(y-view[1])/view[3]+'%';
        }
        function paint(){
            Array.prototype.forEach.call(layer.querySelectorAll('.handle'),function(b){layer.removeChild(b);});
            var active;
            boxes.forEach(function(b){
                b.el.onpointerdown=null;
                var yes=b.r.section===section && picked.indexOf(b.r.id)>=0;
                b.el.classList.toggle('picked',yes);
                b.el.setAttribute('aria-pressed',String(yes));
                if(yes)active=b;
            });
            transfer(false);
            byId('map-selection').hidden = !active;
            byId('map-properties').hidden = picked.length !== 1;
            note.textContent = !active ? 'Коснитесь плитки для выбора.' :
                picked.length > 1 ? 'Выбрано: '+picked.length+'. Угол меняет размер всей группы.' :
                'Тяните выбранную плитку на соседнюю. Угол ↘ меняет размер.';
            if(!active)return;
            var a=active.r, rect=a.rect;
            if(a.fixed)note.textContent='Положение закреплено в конфигурации.';
            else if(picked.length===1)handle(active,false,rect[0]+22,rect[1]+22);
            handle(active,true,rect[0]+rect[2]-14,rect[1]+rect[3]-14);
        }
        regions.forEach(function(r,regionNumber){
            var b=node('button',''), rect=r.rect;
            b.type='button'; b.className='region'; b.dataset.placement=r.id;
            b.setAttribute('aria-label','Выбрать плитку № '+(regionNumber+1));
            position(b,rect[0],rect[1]);b.style.width=100*rect[2]/view[2]+'%';b.style.height=100*rect[3]/view[3]+'%';
            layer.appendChild(b);boxes.push({el:b,r:r});
            b.onclick=function(e){
                if(b.dataset.dragged==='1'){delete b.dataset.dragged;return;}
                if(busy || token!==previewToken || !leaveEdits())return;
                if(r.section!==section){
                    section=r.section;selected=r.id;picked=[];
                    selectedPanel().sections.forEach(function(s,i){if(s.section===section)byId('sections').selectedIndex=i;});
                    showSection(true);mapKey=JSON.stringify([model.draft_id,panel,section,model.draft_version]);
                }
                var multi=byId('map-multi').checked || e.ctrlKey || e.metaKey || e.shiftKey;
                var i=picked.indexOf(r.id);
                if(e.shiftKey && picked.length){
                    var order=selectedSection().tiles.map(function(t){return t.id;});
                    var start=order.indexOf(picked[0]),end=order.indexOf(r.id);
                    picked=order.slice(Math.min(start,end),Math.max(start,end)+1);
                }else if(!multi)picked=[r.id];
                else if(i>=0)picked.splice(i,1);
                else picked.push(r.id);
                selected=r.id;inspectorMode='tile';syncInstances();showInstance();remember();
                paint();
            };
        });
        function handle(box,resize,x,y){
            var h=node('button',resize?'↘':'✥');
            h.type='button';h.className='handle';h.setAttribute('aria-label',resize?'Размер':'Перенос');
            position(h,x,y);layer.appendChild(h);
            h.onpointerdown=function(e){
                if(cancelMap){cancelMap();return;}
                if(busy || token!==previewToken || e.button!==0 || e.isPrimary===false)return;
                var grip=e.currentTarget, current=selectedSection();
                if(!current || current.readonly || current.section!==box.r.section)return;
                e.preventDefault();
                grip.setPointerCapture(e.pointerId);
                var hint=note.textContent;
                var start=box.el.getBoundingClientRect();
                var a=box.r, rect=a.rect, step=a.step, factor=view[2]/layer.getBoundingClientRect().width;
                var dest, dims, moved=false, target;
                // Measure once, before writing transforms. Pointer moves only change two boxes.
                var order=current.tiles.map(function(t){return t.id;});
                var destinations=resize ? [] : boxes.filter(function(b){
                    return b!==box && b.r.section===section && !b.r.fixed;
                }).map(function(b){
                    return {el:b.el, rect:b.el.getBoundingClientRect(), index:order.indexOf(b.r.id)};
                });
                function hit(x,y){
                    for(var i=0;i<destinations.length;i++){
                        var r=destinations[i].rect;
                        if(x>=r.left && x<=r.right && y>=r.top && y<=r.bottom)return destinations[i];
                    }
                }
                function move(ev){
                    if(ev.pointerId!==e.pointerId)return;
                    var dx=ev.clientX-e.clientX, dy=ev.clientY-e.clientY;
                    if(!moved && Math.abs(dx)+Math.abs(dy)<6)return;
                    moved=true;
                    if(resize){
                        var w=Math.round((rect[2]+dx*factor)/step), height=Math.round((rect[3]+dy*factor)/step);
                        w=Math.max(1,Math.min(w,a.cols,64));height=Math.max(1,Math.min(height,64));
                        dims={};
                        if(w!==Math.round(rect[2]/step))dims.w=w/2;
                        if(height!==Math.round(rect[3]/step))dims.h=height/2;
                        note.textContent='Размер '+w/2+' × '+height/2;
                        box.el.style.width=100*(rect[2]+(w-Math.round(rect[2]/step))*step)/view[2]+'%';
                        box.el.style.height=100*(rect[3]+(height-Math.round(rect[3]/step))*step)/view[3]+'%';
                    }else{
                        dest=null;
                        box.el.classList.add('dragging');
                        box.el.style.transform='translate('+dx+'px,'+dy+'px)';
                        var cx=start.left+start.width/2+dx, cy=start.top+start.height/2+dy;
                        var next=hit(ev.clientX,ev.clientY)||hit(cx,cy);
                        if(target!==next){
                            if(target)target.el.classList.remove('drop');
                            if(next)next.el.classList.add('drop');
                            target=next;
                        }
                        if(target)dest=target.index;
                    }
                }
                function stop(){
                    cancelMap=null;grip.onpointermove=grip.onpointerup=grip.onpointercancel=grip.onlostpointercapture=null;
                    box.el.classList.remove('dragging');box.el.style.transform='';
                    note.textContent=hint;
                    box.el.style.width=100*rect[2]/view[2]+'%';box.el.style.height=100*rect[3]/view[3]+'%';
                    if(target)target.el.classList.remove('drop');
                }
                cancelMap=stop;grip.onpointermove=move;grip.onpointercancel=grip.onlostpointercapture=stop;
                grip.onpointerup=function(ev){
                    if(ev.pointerId!==e.pointerId)return;
                    move(ev);stop();
                    if(!moved || busy || token!==previewToken)return;
                    if(grip===box.el){
                        grip.dataset.dragged='1';
                        setTimeout(function(){delete grip.dataset.dragged;},350);
                    }
                    if(resize && dims && Object.keys(dims).length){
                        if(picked.length===1){
                            draftChange('operation',{op:'update_instance',panel:panel,section:section,id:a.id,fields:dims});
                        }else groupChange('update_instances',{fields:dims});
                    }
                    if(!resize && dest!=null && dest>=0 && leaveEdits())operate('place_instance',{id:a.id,index:dest});
                };
            };
            if(!resize)box.el.onpointerdown=h.onpointerdown;
        }
        paint();
    }

    function refreshPad() {
        padToken += 1;
        if (padRequest) { padRequest.abort(); }
        byId('pad').textContent = padOpen ? 'Скрыть пульт' : 'Показать пульт';
        if (!padOpen) { byId('pad-image').hidden = true; byId('pad-status').textContent = ''; return; }
        var query = previewQuery();
        if (query) {
            padRequest = image('/tile/' + encodeURIComponent(panel) + '/' + encodeURIComponent(selected) + '.svg' + query,
                               'pad-image', 'pad-status', padToken);
        }
    }

    function run(method, path, data, success, failure) {
        if (busy) { return; }
        busy = true;
        var focused = document.activeElement;
        var locked = Array.prototype.map.call(document.querySelectorAll('#workspace input, #workspace textarea, #workspace select, #workspace button, #actions button'), function (el) {
            var entry = [el, el.disabled]; el.disabled = true; return entry;
        });
        byId('workspace').setAttribute('aria-busy', 'true');
        request(method, path, data, function (error, result) {
            busy = false;
            locked.forEach(function (entry) { entry[0].disabled = entry[1]; });
            if (focused && document.contains(focused)) { focused.focus({preventScroll: true}); }
            byId('workspace').setAttribute('aria-busy', 'false');
            if (error) {
                errorMessage(error);
                if (failure) { failure(error); }
            } else {
                success(result);
                if (result && result.undo_limited) status('Изменения сохранены. Для такого большого черновика отмена недоступна.');
            }
        });
    }

    window.WBEditorYaml({
        byId:byId, empty:empty, option:option, status:status, leaveEdits:leaveEdits,
        request:request, draftPath:draftPath, busy:function(){return busy;},
        model:function(){return model;}, lock:function(value){busy=value;},
        accept:function(r){
            invalidatePreview();closeInspector(true);inspectorMode='tile';
            selected=null;issue=null;picked=[];padOpen=false;
            model=r;showModel();remember();
        }
    });
    var resumeKey = 'wb-editor:shared';
    var legacyResumeKey = 'wb-editor:' + location.pathname;
    function remember() {
        try {
            if (model) {
                sessionStorage.setItem(resumeKey, JSON.stringify({id: model.draft_id, panel: panel, section: section, tile: selected, version: model.draft_version}));
            } else { sessionStorage.removeItem(resumeKey); }
            sessionStorage.removeItem(legacyResumeKey);
        } catch (err) { /* Storage may be disabled by the browser. */ }
    }
    window.addEventListener('pagehide', function () { if (model) { remember(); } });
    function start() {
        var saved;
        try { saved = JSON.parse(sessionStorage.getItem(resumeKey) || sessionStorage.getItem(legacyResumeKey)); } catch (err) { saved = null; }
        if (!saved || !saved.id) { newDraft(); return; }
        var retry = byId('retry-start');
        retry.hidden = true;
        status('Открывается сохранённый черновик…');
        run('GET', 'drafts/' + encodeURIComponent(saved.id), null, function (result) {
            model = result;
            panel = saved.panel;
            section = saved.version === result.draft_version ? saved.section : null;
            selected = saved.version === result.draft_version ? saved.tile : null;
            byId('actions').hidden = false;
            showModel();
        }, function (error) {
            if (error.code === 'draft_unknown' || error.code === 'base_revision') {
                remember();
                retry.textContent = 'Новый черновик';
            }
            retry.hidden = false;
        });
    }

    function newDraft(published) {
        if (busy) { return; }
        invalidatePreview();
        closeInspector(true);
        inspectorMode = 'tile';
        var retry = byId('retry-start');
        function showRetry() { retry.hidden = false; }
        retry.hidden = true;
        status(published === true ? 'Опубликовано. Открывается следующий черновик…' : 'Создаётся черновик текущей конфигурации…');
        empty('details').hidden = true;
        run('POST', 'drafts', {}, function (result) {
            model = result;
            issue = null;
            panel = panel || initialPanel;
            byId('legacy').hidden = true;
            byId('actions').hidden = false;
            showModel();
            remember();
            if (published === true) { status('Опубликовано. Можно продолжать редактирование в новом черновике.'); }
        }, function (error) {
            if (error.code === 'legacy') {
                byId('legacy').hidden = false;
                byId('actions').hidden = true;
                byId('workspace').hidden = true;
                status('Редактор станет доступен после миграции YAML.');
            } else {
                if (published === true) { status('Опубликовано. Новый черновик открыть не удалось. ' + error.message, true); }
                showRetry();
            }
        });
    }

    byId('retry-start').onclick = start;

    function operate(op, fields) {
        var current = selectedSection();
        var settings = op === 'update_panel' || op === 'update_section';
        if ((!settings && (!current || current.readonly)) || !model || busy) { return; }
        status('Сохранение изменений в черновике…');
        fields.op = op;
        fields.panel = panel;
        fields.section = op === 'update_panel' ? null : section;
        var existingIds = op === 'add_instance' ? current.tiles.map(function (t) { return t.id; }) : [];
        invalidatePreview();
        run('POST', draftPath('/operation?result=panel'), {draft_version: model.draft_version, operation: fields}, function (result) {
            var updated = result.panels[0];
            model.panels = model.panels.map(function (p) { return p.id === updated.id ? updated : p; });
            model.draft_version = result.draft_version;
            model.checked = result.checked;
            issue = null;
            if (panel === fields.panel) {
                byId('panels').options[byId('panels').selectedIndex].textContent = updated.title + ' · ' + updated.id;
                var part = selectedSection();
                if (part) { byId('sections').options[byId('sections').selectedIndex].textContent = part.title + (part.readonly ? ' · только чтение' : ''); }
                if (op === 'add_instance') { byId('new-id').value = ''; search(); }
                if (op === 'add_instance' && part) {
                    var added = part.tiles.find(function (tile) { return existingIds.indexOf(tile.id) < 0; });
                    if (added) {
                        selected = added.id; inspectorMode = 'tile'; padOpen = false;
                        remember(); showInstance();
                    }
                }
                syncInstances();
                if (op === 'remove_instance') { search(); }
                if (op === 'remove_instance' && selected === fields.id) { selected = null; closeInspector(true); showInstance(); }
                if (settings) { rememberSettings(); }
                if (op === 'update_instance') {
                    if (fields.fields.title === '') { byId('inherit-title').hidden = true; }
                }
            }
            empty('details').hidden = true;
            if (op === 'move_instance' || op === 'place_instance') {
                selected=fields.id;inspectorMode='tile';syncInstances();showInstance();remember();
            }
            if (op === 'place_instance' || op === 'move_instance' || op === 'update_instance') {
                picked = [fields.id];mapKey=JSON.stringify([model.draft_id,panel,section,model.draft_version]);
            }
            refreshPreview();
            if (padOpen) { byId('pad-status').textContent = 'Изменения сохранены. Откройте пульт заново для обновления.'; }
            markIssue(null);
            progress();
            byId('edit-status').textContent = 'Сохранено в черновике.';
        }, function () {
            if (model) refreshPreview();
        });
    }

    byId('upgrade-schema').onclick=function(){
        if(window.confirm('Перевести весь черновик на схему 4 без объединения устройств? '+
                'Для ESP32 проверьте interactive у панели и источника, для MCP и Voice — комнаты. '+
                'Изменения вступят в силу после проверки и публикации.')){
            changeStructure({op:'upgrade_schema',panel:panel,section:null});
        }
    };
    byId('simplify-ids').onclick=function(){
        if(window.confirm('Убрать старые ID во всех панелях? Найдено: '+model.legacy_placements+
                '. Проверьте черновик перед публикацией. Оформление и комментарии в изменённых YAML могут потеряться.')){
            changeStructure({op:'simplify_instances',panel:panel,section:null});
        }
    };
    function changeStructure(operation, form) {
        if (busy || !model || !leaveEdits()) { return; }
        byId('structure-status').textContent = 'Сохранение в черновике…';
        run('POST', draftPath('/operation'), {draft_version: model.draft_version, operation: operation}, function (result) {
            if (operation.op === 'assign_screen' && !model.rooms) {
                model.screens = result.screens;
                model.checked = result.checked;
                model.draft_version = result.draft_version;
                var names = empty('screen-names');
                model.screens.forEach(function (entry) { if (entry.name) { option(names, entry.name, entry.panel); } });
                byId('screen-list').textContent = 'Назначенные экраны: ' + model.screens.filter(function (entry) {
                    return entry.panel === panel;
                }).map(function (entry) { return entry.name || 'Имя скрыто'; }).join(', ');
            } else {
                invalidatePreview(); closeInspector(true); inspectorMode = 'tile'; padOpen = false;
                issue = null; selected = null; section = null; model = result;
                if (operation.op === 'add_panel') { panel = operation.panel; }
                if (operation.op === 'copy_panel') { panel = operation.new_panel; }
                if (operation.op === 'copy_section') { section = operation.section + 1; }
                if (operation.op === 'add_section') {
                    var changed = model.panels.filter(function (p) { return p.id === panel; })[0];
                    section = changed.sections[changed.sections.length - 1].section;
                }
                byId('preview-image').hidden = true;
                showModel();
            }
            if (form) { form.reset(); }
            empty('details').hidden = true; progress();
            byId('structure-status').textContent = 'Сохранено в черновике. Для применения нажмите «Опубликовать».';
        }, function (error) { byId('structure-status').textContent = error.message; });
    }

    byId('copy-panel').onclick = function () {
        if (busy || !selectedPanel()) { return; }
        var id = window.prompt('ID копии панели', (panel + '-copy').slice(0, 64));
        if (!id) { return; }
        var title = window.prompt('Название копии', selectedPanel().title + ' — копия');
        if (!title) { return; }
        changeStructure({op: 'copy_panel', panel: panel, section: null, new_panel: id.trim(), title: title.trim()});
    };
    byId('copy-section').onclick = function () {
        if (busy || section == null) { return; }
        var title = window.prompt('Название копии секции', selectedSection().title + ' — копия');
        if (title) { changeStructure({op: 'copy_section', panel: panel, section: section, title: title.trim()}); }
    };

    byId('create-panel').onsubmit = function (event) {
        event.preventDefault();
        changeStructure({op: 'add_panel', panel: this.elements.key.value.trim(), title: this.elements.caption.value.trim(), section: null}, this);
    };
    byId('remove-panel').onclick = function () {
        if (window.confirm('Удалить панель «' + selectedPanel().title + '» вместе со всеми её разделами и плитками из черновика?')) {
            changeStructure({op: 'remove_panel', panel: panel, section: null});
        }
    };
    byId('create-section').onsubmit = function (event) {
        event.preventDefault();
        var parts = selectedPanel().sections;
        if (parts.length === 1 && parts[0].section == null && parts[0].tiles.length &&
            !window.confirm('Существующие плитки панели перейдут в первый раздел. Продолжить?')) { return; }
        changeStructure({op: 'add_section', panel: panel, section: null, title: this.elements.caption.value.trim()}, this);
    };
    byId('remove-section').onclick = function () {
        if (section != null && window.confirm('Удалить раздел «' + selectedSection().title + '» вместе с его плитками из черновика?')) {
            changeStructure({op: 'remove_section', panel: panel, section: section});
        }
    };
    byId('assign-screen').onsubmit = function (event) {
        event.preventDefault();
        changeStructure({op: 'assign_screen', panel: panel, section: null, screen: this.elements.screen.value.trim()}, this);
    };

    function receivedRevision(revision, message) {
        model = null;
        remember();
        previewToken += 1;
        byId('workspace').hidden = true;
        byId('check').disabled = true;
        byId('publish').disabled = true;
        status(message, false);
    }

    byId('restart').onclick = function () {
        if (model && model.draft_version && !window.confirm('Открыть новый черновик? Незавершённая работа останется в предыдущем черновике до истечения его срока.')) { return; }
        newDraft();
    };
    byId('panels').onchange = function () {
        var next = byId('panels').value;
        byId('panels').value = panel;
        if (busy || !leaveEdits()) { return; }
        byId('panels').value = next;
        closeInspector(true); inspectorMode = 'tile'; section = null; selected = null;
        byId('preview-image').hidden = true; showPanel();
    };
    byId('sections').onchange = function () {
        var next = byId('sections').selectedIndex;
        selectedPanel().sections.forEach(function (s, i) { if (s.section === section) { byId('sections').selectedIndex = i; } });
        if (busy || !leaveEdits()) { return; }
        byId('sections').selectedIndex = next;
        closeInspector(true); inspectorMode = 'tile'; selected = null; showSection();
    };
    byId('search').oninput = search;
    byId('library-link').onclick = function (event) {
        if (busy || !leaveEdits()) { event.preventDefault(); return; }
        remember();
    };
    Array.prototype.forEach.call(document.querySelectorAll('.editor-nav a'),function(a){
        a.onclick=byId('library-link').onclick;
    });
    byId('esp-page').onchange = function () { refreshPreview(true); };
    byId('preview-renderer').onchange = function () { refreshPreview(true); };
    byId('theme').onchange = function () { refreshPreview(true); };
    byId('cols').onchange = function () { refreshPreview(true); };
    byId('refresh-preview').onclick = function () { refreshPreview(true); };
    byId('pad').onclick = function () {
        padOpen = !padOpen;
        refreshPad();
    };
    byId('add').onclick = function () {
        var source = byId('elements').value;
        var fields = {element: source};
        if (model.inline_tiles && source.indexOf('copy:') === 0) { fields = {element: source.slice(5)}; }
        var id = byId('new-id').value.trim();
        if (model.inline_tiles && !model.rooms && id) { fields.id = id; }
        if (leaveEdits()) { operate('add_instance', fields); }
    };
    byId('remove').onclick = function () {
        if (window.confirm('Убрать с панели ' + (currentTile().element || selected) + '?')) { operate('remove_instance', {id: selected}); }
    };
    byId('preview-size').onchange=function(){
        byId('map-frame').style.width=this.value?this.value+'px':'';
        byId('preview-image').style.width=this.value?'100%':'';
        refreshPreview();
    };
    byId('view-clear').onclick=function(){byId('tile-icon').value=byId('tile-template').value='';};
    byId('inherit-title').onclick = function () {
        operate('update_instance', {id: selected, fields: {title: ''}});
    };
    byId('placement').onsubmit = function (event) {
        event.preventDefault();
        var tile = currentTile();
        if (!tile) { return; }
        var fields = {};
        ['width', 'height'].forEach(function (id) {
            var field = id.charAt(0);
            var value = byId(id).value;
            if (value !== (tile[field] == null ? '' : String(tile[field]))) {
                fields[field] = value === '' ? null : Number(value);
            }
        });
        if (!byId('local-view').hidden) ['icon','template'].forEach(function(k){
            var val=byId('tile-'+k).value.trim();
            if(val!==(tile[k]||'')) fields[k]=val;
        });
        if (byId('title').value !== (tile.title || '')) { fields.title = byId('title').value; }
        if (Object.keys(fields).length) { operate('update_instance', {id: selected, fields: fields}); }
        else { status('Поля плитки не изменились.'); }
    };
    byId('check').onclick = function () {
        run('GET', draftPath('/diff'), null, function (diff) {
            var target = empty('details');
            var s = diff.summary;
            affectedPanels = diff.affected_panels || [];
            markIssue(null);
            model.checked = model.draft_version === diff.draft_version;
            target.hidden = false;
            target.appendChild(node('h2', 'Изменения черновика'));
            if (affectedPanels.length) { target.appendChild(node('p', 'Затронутые панели: ' + affectedPanels.join(', '))); }
            target.appendChild(node('p', 'Файлы к записи · ' + s.writes + '. Экземпляры: добавлено ' +
                                    s.instances.added + ', удалено ' + s.instances.removed +
                                    ', изменено ' + s.instances.changed + '.'));
            var list = node('ul', '');
            diff.operations.forEach(function (op) {
                list.appendChild(node('li', (operationNames[op.op] || 'Изменение') + ' · ' + (op.panel ? op.panel + ' · ' : '') +
                                      (op.new_panel || op.element || op.room || (/^ref-/.test(op.id) ? 'плитка' : op.id) || '') + (op.ids ? ' · ' + 'плиток ' + op.ids.length : '') + (op.file ? ' · ' + op.file : '') + (op.fields ? ' · ' + op.fields.join(', ') : '')));
            });
            target.appendChild(list);
            progress();
            byId('publish').disabled = !s.writes && !s.deletes;
        });
    };
    byId('publish').onclick = function () {
        if (!model || busy || !leaveEdits()) { return; }
        function confirmPublish() {
            if (!window.confirm('Применить проверенные изменения? Затронутые панели: ' + affectedPanels.join(', '))) { progress(); return; }
            status('Публикация изменений…');
            previewToken += 1;
            function continueEditing(revision) {
                empty('details').hidden = true;
                receivedRevision(revision, 'Опубликовано');
                newDraft(true);
            }
            var receipt = draftPath('/publication');
            run('POST', draftPath('/publish'), {draft_version: model.draft_version}, continueEditing, function (error) {
                if (error.code && error.code !== 'editor_failure') { return; }
                status('Ответ о публикации не получен. Проверяется результат…');
                busy = true;
                function checkResult() {
                    request('GET', receipt, null, function (problem, result) {
                        if (!problem && result.pending) {
                            window.setTimeout(checkResult, 1500);
                            return;
                        }
                        busy = false;
                        if (!problem && result.revision) { continueEditing(result.revision); }
                        else { status('Публикация не подтверждена. Откройте историю и проверьте рабочую панель.', true); }
                    });
                }
                checkResult();
            });
        }
        status('Проверка черновика перед публикацией…');
        run('GET', draftPath('/diff'), null, function (diff) {
            if (!diff.summary.writes && !diff.summary.deletes) {
                status('Черновик совпадает с рабочей конфигурацией.');
                byId('publish').disabled = true;
                return;
            }
            model.checked = model.draft_version === diff.draft_version;
            affectedPanels = diff.affected_panels || [];
            if (model.checked) { confirmPublish(); }
        });
    };
    byId('history').onclick = function () {
        run('GET', 'revisions', null, function (history) {
            var target = empty('details');
            target.hidden = false;
            target.appendChild(node('h2', 'История ревизий'));
            if (!history.revisions.length) { target.appendChild(node('p', 'Ревизий пока нет.')); }
            history.revisions.forEach(function (item) {
                var row = node('p', new Date(item.timestamp).toLocaleString('ru-RU') + ' · ' + ({
                    initial:'Исходная версия', publish:'Публикация', rollback:'Восстановление', external:'Изменения в файлах',
                    migration:'Миграция', device_merge:'Объединение и комнаты'
                }[item.action] || item.action) + (item.id === history.head ? ' · текущая' : '') + ' ');
                if (item.id !== history.head) {
                    var original = item.id === 'legacy-0';
                    var button = node('button', original ? 'Вернуть конфигурацию до миграции' : 'Откатить к этой ревизии');
                    button.onclick = function () {
                        if (!window.confirm(original ? 'Восстановить исходные файлы? Панели вернутся к состоянию до миграции. Для дальнейшего редактирования потребуется миграция через терминал.' : 'Восстановить снимок от ' + new Date(item.timestamp).toLocaleString('ru-RU') + ' как новую ревизию?')) { return; }
                        run('POST', 'rollback', {revision: item.id, base_revision: history.head, confirm: true}, function (rev) {
                            receivedRevision(rev, 'Откат выполнен');
                            if (original) { newDraft(); } else { byId('history').click(); }
                        });
                    };
                    row.appendChild(button);
                    var remove = node('button', 'Удалить ревизию');
                    remove.onclick = function () {
                        if (!window.confirm('Удалить снимок от ' + new Date(item.timestamp).toLocaleString('ru-RU') + '? Откат к нему станет недоступен.')) { return; }
                        run('POST', 'revisions/delete', {revision: item.id, base_revision: history.head, confirm: true}, function () {
                            status('Ревизия удалена.');
                            byId('history').click();
                        });
                    };
                    row.appendChild(remove);
                }
                target.appendChild(row);
            });
        });
    };
    start();

}());
