window.WBEditorProfiles = function(host, model, current) {
    'use strict';
    var byId=host.byId, empty=host.empty, option=host.option, node=host.node;
    var view=host.view, changeStructure=host.changeStructure;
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
};
