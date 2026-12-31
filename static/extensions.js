(function(){
  'use strict';
  function el(id){return document.getElementById(id);}
  function node(parent, tag, text, cls){
    var n=document.createElement(tag);
    if(cls)n.className=cls;
    if(text)n.textContent=text;
    parent.appendChild(n);
    return n;
  }
  function note(id, text, error){
    el(id).textContent=text;
    el(id).className=error?'error':'';
  }
  function badge(id,text,ok){el(id).textContent=text;el(id).className='badge'+(ok?' on':'');}
  var lan=!window.isSecureContext&&el('admin').getAttribute('data-lan')==='1';
  var admin='', model, panels=[], devices=[], epoch=0;
  function request(path,data,callback,feedback,button){
    var x=new XMLHttpRequest(), ticket=epoch;
    if(button)button.disabled=true;
    if(feedback)note(feedback,'Проверяю…');
    x.open('POST',path);
    x.timeout=(data.op==='tls'||data.op==='bridge'||data.op==='bridge_config')?310000:60000;
    x.setRequestHeader('Content-Type','application/json');
    x.setRequestHeader('X-WB-Editor','1');
    if(lan)x.setRequestHeader('X-WB-LAN','1');
    var manual=!!admin;
    if(admin)x.setRequestHeader('X-MCP-Admin',admin);
    else x.setRequestHeader('X-WB-Session','1');
    x.onloadend=function(){
      if(ticket!==epoch)return;
      if(button)button.disabled=false;
      if(x.status===403&&!manual){
        if(el('login').hidden)location.reload();
        else note('status','');
        return;
      }
      if(data.op==='tls'&&data.settings.confirm&&(!x.status||x.status===502||x.status===504)){
        note(feedback,'Соединение прервано. Операция может продолжаться на WB. Через несколько минут нажмите «Обновить» перед повтором.',true);
        return;
      }
      var r;
      try{r=JSON.parse(x.responseText);}catch(ignore){}
      if(!r||x.status!==200||r.error){
        var reason=r&&r.error;
        note(feedback||'status',reason?(reason.message||reason):'Нет ответа. Обновите страницу для проверки результата.',true);
        return;
      }
      if(feedback)note(feedback,'');
      callback(r);
    };
    x.send(JSON.stringify(data));
  }
  function ext(op,value,done,id,button){request('extensions',{op:op,settings:value},done,id,button);}
  function mcp(data,done,id,button){request('integrations/mcp',data,done,id,button);}
  function tlsOptions(t){
    var box=el('tls-options'),ip,port;
    box.textContent='';
    function command(action,title,warning){
      var b=node(box,'button',title,'minor');
      b.type='button';
      b.onclick=function(){
        var data={action:action,confirm:true},question=warning;
        if(action==='setup'){
          if(!ip.value||!port.checkValidity()){note('tls-result','Проверьте адрес и порт.',true);return;}
          data.address=ip.value;data.port=Number(port.value);
          question='Открыть HTTPS только по адресу '+ip.value.split('/')[0]+':'+port.value+'/panel/?';
        }
        if(!window.confirm(question))return;
        ext('tls',data,function(r){
          serviceRows(r);
          note('tls-result','Настройки применены.');
        },'tls-result',b);
      };
    }
    if(t.url){
      var link=node(box,'a',t.url);
      link.href=t.url;link.target='_blank';link.rel='noopener';
      node(box,'p','SHA-256 · '+t.fingerprint);
      node(box,'button','Скачать сертификат').onclick=function(){
        ext('tls',{action:'download'},function(r){
          var raw=atob(r.der),bytes=new Uint8Array(raw.length),i;
          for(i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
          var url=URL.createObjectURL(new Blob([bytes],{type:'application/x-x509-ca-cert'}));
          var a=node(box,'a','');
          a.download='panel-ca.crt';a.href=url;a.click();box.removeChild(a);
          setTimeout(function(){URL.revokeObjectURL(url);},60000);
        },'tls-result',this);
      };
      if(t.ops){
        command('reissue','Перевыпустить сертификат сервера',t.mode==='legacy'?'Потребуется заменить профиль на всех клиентах. Продолжить?':'Перевыпустить сертификат с прежним центром?');
        command('disable','Отключить HTTPS','Удалится ключ центра. Для повторного включения понадобится новый профиль. Текущая HTTPS-страница потеряет связь. Продолжить?');
      }
    }else if(t.mode==='off'&&t.ops){
      if(!t.addresses.length){node(box,'p','Нет активных частных адресов IPv4. Проверьте сеть WB.');return;}
      ip=node(node(box,'label','Адрес WB и сеть доступа'),'select','');
      t.addresses.forEach(function(addr){
        var name=(t.interfaces||{})[addr];
        var opt=node(ip,'option',name?name+' · '+addr:addr);opt.value=addr;
        if(addr.split('/')[0]===location.hostname)opt.selected=true;
      });
      port=node(node(box,'label','Порт'),'input','');
      port.type='number';port.required=true;port.min='1024';port.max='65535';port.value='8443';
      var hint=node(box,'small','');
      ip.onchange=function(){
        var choices=(t.ports||{})[ip.value]||{},free=[],busy=[];
        ['8443','9443','10443'].forEach(function(n){
          if(choices[n]===0)free.push(n);
          else if(choices[n])busy.push(n);
        });
        if(free.length)port.value=free[0];
        hint.textContent=(busy.length?'Недоступны на WB: '+busy.join(', ')+'. ':'')+
          'Доступ к панели получат устройства выбранной подсети.';
      };
      ip.onchange();
      command('setup','Включить HTTPS','');
    }
    if(!t.ops)node(box,'p','Для управления выполните на WB в каталоге панели sh update.sh --enable-ops и обновите список служб.');
  }
  function ota(options,button){
    var box=el('ota-list');
    ext('ota',options,function(d){
      box.textContent='';
      function select(parent,label,items,value){
        var field=node(node(parent,'label',label),'select');
        items.forEach(function(a){node(field,'option',a[1]).value=a[0];});
        field.value=value;
        field.disabled=!d.writable;
        return field;
      }
      function versions(parent,label,empty,current){
        var list=[['',empty]];
        d.versions.forEach(function(v){list.push([v,v]);});
        if(current&&d.versions.indexOf(current)<0)list.push([current,current+' · нет файла в списке']);
        return select(parent,label,list,current);
      }
      function submit(parent,title,get){
        if(!d.writable)return;
        var save=node(parent,'button',title);
        save.type='button';
        save.onclick=function(){
          if(!window.confirm('Сохранить правила OTA? При следующей проверке экран может перезагрузиться.'))return;
          var change=get();
          change.revision=d.revision;change.confirm=true;
          ota(change,save);
        };
      }
      node(box,'p','Стабильная версия · '+(d.stable||'не опубликована')+'. Прошивки до 0.14.0 используют только общую версию.');
      if(!d.writable)node(box,'p','Для изменения OTA войдите по HTTPS.');
      if(!d.rows.length)node(box,'p','Назначьте ESP32 панель в редакторе экранов.');
      var names=[['','Без пробы']], times=[], events={installed:'Установка подтверждена',rollback:'Откат',failed:'Ошибка загрузки',invalid:'Ошибка манифеста',ok:'Проверка'};
      for(var i=0;i<24;i++)times.push([String(i),('0'+i).slice(-2)+':00']);
      d.rows.forEach(function(s){
        names.push([s.id,s.title+' · '+s.id]);
        var card=node(box,'div','','bridge-card'), r=s.report;
        node(card,'strong',s.title+' · '+s.panel);
        node(card,'small',s.id+' · '+(s.online?'На связи':r.seen?'Нет связи':'Ещё нет отчёта'));
        if(r.seen){
          node(card,'p',r.board+' · '+(r.ip||'IP неизвестен')+' · v'+r.version);
          node(card,'small','Раскладка '+r.layout+' · '+new Date(r.seen*1000).toLocaleString());
          if(r.result)node(card,'p',events[r.result]+' · '+new Date(r.at*1000).toLocaleString());
          if(r.event==='invalid')node(card,'p',events.invalid,'error');
        }
        var detail=node(card,'details'),rule=s.rule;
        node(detail,'summary','OTA · '+({stable:'Стабильный',dev:'Разработка',off:'Выключено'})[rule.channel]+(rule.pin?' · закреплена '+rule.pin:'')+(d.test===s.id?' · проба':'')+' · сейчас '+(s.offered||'пауза'));
        var channel=select(detail,'Канал',[['stable','Стабильный'],['dev','Для разработки'],['off','Отключить OTA']],rule.channel);
        var pin=versions(detail,'Закрепить версию','Следовать каналу',rule.pin);
        var hours=node(detail,'div','','ota-hours');
        var start=select(hours,'С',times,rule.start),end=select(hours,'До',times,rule.end);
        node(detail,'p','По часам WB. Одинаковое время разрешает обновления круглосуточно. Понижения версии нет.');
        submit(detail,'Сохранить для '+s.id,function(){
          return {id:s.id,rule:{channel:channel.value,pin:pin.value,start:Number(start.value),end:Number(end.value)}};
        });
      });
      var group=node(box,'details');
      node(group,'summary','Канал dev и пробное обновление');
      node(group,'p','Для пробы используйте отдельную версию, опубликованную с --no-latest. Выберите один экран без закрепления. Чтобы закончить пробу, очистите оба поля пробы.');
      var dev=versions(group,'Версия dev','Пауза',d.dev);
      var test=select(group,'Пробный экран',names,d.test);
      var trial=versions(group,'Версия для пробы','Без пробы',d.trial);
      submit(group,'Сохранить правила выпуска',function(){return {dev:dev.value,test:test.value,trial:trial.value};});
      if(options)note('ota-note','Правила OTA сохранены.');
    },'ota-note',button);
  }
  el('ota-refresh').onclick=function(){ota(null,this);};
  function bridgeSettings(card,item,canApply){
    var details=node(card,'details'), feedback='bridge-settings-'+item.id;
    node(details,'summary','Настройки');
    var box=node(details,'div'), status=node(details,'p');
    status.id=feedback;
    var check=node(details,'button','Прочитать заново','minor');
    check.type='button';
    function read(){
      box.textContent='';
      ext('bridge_config',{action:'read',id:item.id},render,feedback,check);
    }
    check.onclick=read;
    details.ontoggle=function(){if(details.open&&!box.firstChild&&!check.disabled)read();};
    function render(data){
      box.textContent='';
      var labels={tcp:'Есть TCP-соединение процесса. Это может быть MQTT. Ответ прибора не проверен.',
        none:'Служба активна, установленных TCP-соединений нет.',
        unknown:'Состояние соединения неизвестно.',inactive:'Служба остановлена.'};
      node(box,'p',labels[data.connection]);
      if(!data.fields.length){node(box,'p','Нет поддерживаемых полей config.json.');return;}
      var group, generation=0, review;
      var inputs=data.fields.map(function(f){
        if(group!==f.group){group=f.group;node(box,'strong',group);}
        var label=node(box,'label',f.label+' · '+f.key);
        var input=node(label,f.kind==='boolean'?'select':'input');
        if(f.kind==='boolean'){
          node(input,'option','Да').value='true';
          node(input,'option','Нет').value='false';
        }else if(f.kind==='secret'){
          input.type='password';input.autocomplete='new-password';
          input.placeholder=data.can_replace_secrets?'Оставить прежнее':'Замена доступна по HTTPS';
        }else if(f.kind==='number'||f.kind==='integer'){
          input.type='number';input.step=f.kind==='integer'?'1':'any';
        }
        if(f.kind!=='secret')input.value=String(f.value);
        input.disabled=!canApply||(f.kind==='secret'&&!data.can_replace_secrets);
        input.oninput=input.onchange=function(){generation++;review.textContent='';note(feedback,'');};
        return input;
      });
      if(!canApply){node(box,'p','Для записи включите управление службами на WB.');return;}
      var preview=node(box,'button','Проверить изменения','minor');
      preview.type='button';
      review=node(box,'div');
      preview.onclick=function(){
        review.textContent='';
        var changes=[], stamp=++generation, invalid=false;
        data.fields.forEach(function(f,i){
          if(inputs[i].disabled)return;
          var v=inputs[i].value;
          if(f.kind==='secret'&&!v)return;
          if(f.kind==='boolean')v=v==='true';
          if(f.kind==='integer'||f.kind==='number'){
            if(!v||!inputs[i].validity.valid)invalid=true;
            v=Number(v);
          }
          if(v!==f.value)changes.push({index:f.index,value:v});
        });
        if(invalid||!changes.length){note(feedback,invalid?'Проверьте числа.':'Нет изменений.',true);return;}
        var body={id:item.id,action:'preview',revision:data.revision,changes:changes};
        ext('bridge_config',body,function(plan){
          if(stamp!==generation)return;
          plan.diff.forEach(function(row){
            node(review,'p',row.label+' · '+(row.after===null?'Будет заменён скрытый параметр':row.before+' → '+row.after));
          });
          node(review,'p','Работающая служба перезапустится. Остановленная останется выключенной.');
          var apply=node(review,'button','Применить изменения');
          apply.type='button';
          apply.onclick=function(){
            if(stamp!==generation)return;
            body.action='apply';body.confirm=true;body.approval=plan.approval;
            ext('bridge_config',body,function(result){
              render(result);note(feedback,'Настройки сохранены. '+labels[result.connection]);
            },feedback,apply);
          };
        },feedback,preview);
      };
    }
  }
  function bridgeRows(r){
    var box=el('bridge-list'),titles={install:'Установить',update:'Обновить',rollback:'Восстановить'};
    box.textContent='';
    el('bridge-box').hidden=false;
    r.bridges.forEach(function(item){
      var card=node(box,'div','','bridge-card');
      node(card,'strong',item.name);
      node(card,'small',item.current?'Установлена · '+item.current:'Нет установки');
      if(item.candidate)node(card,'p','В каталоге · '+item.candidate);
      if(item.note)node(card,'p',item.note);
      if(item.current)bridgeSettings(card,item,r.bridge_ops);
      item.actions.forEach(function(action){
        var title=titles[action]+(action==='rollback'?' · '+item.previous:'');
        var button=node(card,'button',title,'minor');
        button.type='button';button.disabled=!r.bridge_ops;
        button.onclick=function(){
          var warn=action==='rollback'?'Вернутся версия и настройки резервной копии.':
            action==='install'?'Служба запустится с настройками пакета.':'Служба будет перезапущена с текущими настройками.';
          if(!window.confirm(title+' «'+item.name+'»? '+warn))return;
          ext('bridge',{id:item.id,action:action,revision:item.revision,confirm:true},function(result){
            serviceRows(result);
            note('bridge-note',item.name+' · проверка запуска пройдена.');
          },'bridge-note',button);
        };
      });
    });
    if(!r.bridge_ops)node(box,'p','Для управления пакетами обновите обработчик на WB · sh update.sh --enable-ops');
  }
  function journal(parent,source){
    var details=node(parent,'details','','journal');
    node(details,'summary','Журнал');
    var select=node(node(details,'label','Период'),'select');
    [['15','15 минут'],['60','1 час'],['360','6 часов'],['1440','24 часа']].forEach(function(opt){
      node(select,'option',opt[1]).value=opt[0];
    });
    select.value='60';
    var button=node(details,'button','Показать журнал','minor');
    button.type='button';
    var status=node(details,'p'), out=node(details,'div');
    status.id='journal-'+source;
    status.setAttribute('role','status');
    select.onchange=function(){out.textContent='';status.textContent='';};
    button.onclick=function(){
      out.textContent='';
      var period=select.value;
      ext('journal',{source:source,minutes:Number(period)},function(data){
        if(period!==select.value||!document.body.contains(details))return;
        if(!data.count){note(status.id,'За выбранный период записей нет.');return;}
        node(out,'p','Записей '+data.count+', скрыто '+data.hidden+'. Перед отправкой проверьте текст. В нём могут остаться адреса и названия устройств.');
        var find=node(node(out,'label','Найти в журнале'),'input');
        find.type='search';find.autocomplete='off';find.placeholder='Слово или фраза';
        var total=node(out,'small',''),lines=data.text.split('\n');
        find.oninput=function(){
          var q=find.value.toLowerCase(), matches=lines.filter(function(line){
            return line.toLowerCase().indexOf(q)>=0;
          });
          total.textContent=q?'Строк найдено · '+matches.length:'';
          log.textContent=matches.join('\n');log.scrollTop=0;
        };
        var download=node(out,'button','Скачать журнал');
        download.type='button';
        download.onclick=function(){
          var url=URL.createObjectURL(new Blob(['\uFEFF',data.text],{type:'text/plain;charset=utf-8'}));
          var a=node(out,'a');
          a.href=url;a.download=data.filename;a.click();out.removeChild(a);
          setTimeout(function(){URL.revokeObjectURL(url);},60000);
        };
        var log=node(out,'pre',data.text);
        log.tabIndex=0;
        log.scrollTop=log.scrollHeight;
      },status.id,button);
    };
  }
  function serviceRows(r){
    if(r.bridges)bridgeRows(r);
    if(r.tls){
      var t=r.tls, msg={
        off:'Отключён.',unknown:'Срок сертификата недоступен.',
        legacy:'Старый профиль без автопродления. Перевыпустите сертификат и замените профиль.',
        stopped:'Таймер выключен. Повторите --enable-https со своим IP и префиксом.',
        auto:'Таймер активен. Ежедневная проверка, продление за 30 дней.'
      }[t.mode];
      if(t.server){
        msg+=' Сервер до '+new Date(t.server*1000).toLocaleDateString('ru-RU')+
          ', центр до '+new Date(t.ca*1000).toLocaleDateString('ru-RU')+'.';
        if(t.server*1000<Date.now())msg+=' Сертификат истёк.';
        if(t.ca*1000-Date.now()<366*86400000)msg+=' Скоро потребуется замена профиля.';
      }
      tlsOptions(t);
      el('tls-info').hidden=false;
      note('tls-status',msg,t.mode==='stopped'||t.mode==='unknown'||t.server*1000<Date.now());
    }
    if(r.journals){
      el('more-logs').hidden=false;
      el('extra-logs').textContent='';
      Object.keys(r.journals).forEach(function(id){
        var block=node(el('extra-logs'),'div','','bridge-card');
        node(block,'strong',r.journals[id]);
        journal(block,id);
      });
    }
    if(!r.services)return;
    el('services').textContent='';
    el('ops-help').hidden=!!r.control;
    r.services.forEach(function(s){
      var row=node(el('services'),'div','','row spread');
      var label=node(row,'strong',s.name);
      node(label,'small',s.unit);
      node(row,'span',s.state,'badge'+(s.state==='Работает'?' on':''));
      journal(el('services'),s.unit);
      if(!r.control)return;
      function command(action,title){
        var b=node(row,'button',title,'minor');
        b.type='button';
        b.onclick=function(){
          if(!window.confirm(title+' «'+s.name+'»? Связь с устройствами может прерваться.'))return;
          ext('service',{action:action,unit:s.unit,confirm:true},function(result){
            serviceRows(result);
            note('service-note',s.name+' · '+title+' — команда выполнена.');
          },'service-note',b);
        };
      }
      if(s.state==='Работает'){
        command('restart','Перезапустить');
        command('stop','Остановить');
      }else if(s.state==='Остановлена'||s.state==='Ошибка')command('start','Запустить');
    });
  }
  function services(){
    ext('services',null,function(r){
      serviceRows(r);
      note('service-note',r.control?'Выберите действие и подтвердите его.':'Доступен просмотр состояния служб.');
    },'service-note',el('refresh'));
  }
  function runtime(r){
    var s=r.runtime, state=s.running?(s.write?'write':'read'):'off';
    el('access').value=state;
    el('mcp').hidden=false;
    el('test').disabled=!s.running;
    badge('mcp-state',s.error?'Ошибка':s.running?(s.write?'Управление':'Чтение'):'Отключён',s.running);
    if(r.issued){
      el('bearer').hidden=false;
      el('client-key').value=r.issued;
    }
  }
  el('mcp').onsubmit=function(e){
    e.preventDefault();
    var mode=el('access').value;
    if(!confirm('Применить «'+el('access').selectedOptions[0].text+'»? При смене режима замените токен в клиентах.'))return;
    el('hide-client').click();
    mcp({op:'save',mode:mode,rotate:false},runtime,'mcp-result',el('mcp').querySelector('button'));
  };
  el('test').onclick=function(){
    mcp({name:'find_elements',args:{}},function(r){
      note('mcp-result','Каталог доступен · устройств '+r.result.elements.length);
    },'mcp-result',this);
  };
  el('hide-client').onclick=function(){el('client-key').value='';el('bearer').hidden=true;};
  function choice(parent,title,sub,checked){
    var l=node(parent,'label','','choice'), box=node(l,'input');
    box.type='checkbox';box.checked=checked;
    var span=node(l,'span',title);
    if(sub)node(span,'small',sub);
    return box;
  }
  function filter(){
    var query=el('filter').value.toLowerCase().trim(), total=0, allowed=0;
    devices.forEach(function(d){
      d.visible=panels.some(function(p){return p.box.checked&&d.item.panels.indexOf(p.id)!==-1;});
      d.row.hidden=!d.visible||d.row.textContent.toLowerCase().indexOf(query)===-1;
      if(d.visible){total++;if(d.box.checked)allowed++;}
    });
    note('count',total?'Выбрано '+allowed+' из '+total:'Нет доступных устройств. Проверьте панели, комнаты и права источников.');
  }
  el('filter').oninput=filter;
  var choices=[];
  function scope(){
    var s=model.screens[el('profile').selectedIndex];
    choices=[];el('scope').textContent='';
    if(s)model.devices.forEach(function(d){
      if(d.selected&&d.panels.indexOf(s.panel)>=0&&s.rooms.indexOf(d.room_id)>=0){
        choices.push({id:d.id,box:choice(el('scope'),d.title,d.room+' · '+d.id,false)});
      }
    });
    el('pair').disabled=lan||!choices.length||model.mode!=='control';
    el('revoke').disabled=!s||!s.paired;
    note('pair-result',lan?'Привязка с ключом требует HTTPS. Для HTTP выберите «Как на панели».':!s?'Добавьте профиль браузера с комнатами в редакторе экранов.':
      !choices.length?'Проверьте выбранные устройства, комнаты и панель.':'Отметьте устройства, доступные с экрана.');
  }
  el('profile').onchange=scope;
  function grant(remove){
    var s=model.screens[el('profile').selectedIndex],id=s.id;
    var list=choices.filter(function(c){return c.box.checked;}).map(function(c){return c.id;});
    if(!remove&&!list.length){note('pair-result','Выберите устройства.',true);return;}
    if(!confirm((remove?'Отозвать доступ':'Разрешить управление в этом браузере')+' · '+s.title+'?'))return;
    ext(remove?'revoke':'pair',{screen:id,revision:model.revision,devices:list,
      mic:el('mic').checked,quick:el('quick').checked},function(){
      s.paired=!remove;
      el('revoke').disabled=remove;
      if(!remove){
        try{localStorage.setItem('wb-display-id',id);}catch(ignore){note('pair-result','Разрешите хранение данных браузера.',true);return;}
      }
      note('pair-result',remove?'Доступ отозван.':'Готово. Откройте панель заново в этом браузере.');
    },'pair-result',el(remove?'revoke':'pair'));
  }
  el('pair').onclick=function(){grant(false);};
  el('revoke').onclick=function(){grant(true);};
  var selectedRooms=[];
  function assignBrowser(id){
    try{localStorage.setItem('wb-display-id',id);}
    catch(e){note('browser-result','Разрешите хранение данных сайта и выберите профиль ещё раз.',true);return;}
    el('new-browser').hidden=el('reuse').hidden=true;
    note('browser-result','Профиль назначен. Выйдите из настроек на общем экране.');
    el('browser-open').hidden=false;
  }
  el('reuse-browser').onchange=function(){
    el('new-browser').hidden=!!this.value;
    el('bind-browser').hidden=!this.value;
  };
  el('bind-browser').onclick=function(){
    if(el('reuse-browser').value)assignBrowser(el('reuse-browser').value);
  };
  function registration(m){
    if(!/[?&]register=1(?:&|$)/.test(location.search))return;
    el('registration').hidden=false;
    if(m.schema!==4){
      el('new-browser').hidden=true;
      note('browser-result','Для регистрации нужна схема 4.',true);
      return;
    }
    if(!el('browser-open').hidden)return;
    var menu=el('reuse-browser');
    menu.options.length=0;
    node(menu,'option','Новый профиль').value='';
    m.browsers.forEach(function(s){node(menu,'option',s.title+' · '+s.panel).value=s.id;});
    menu.onchange();
    selectedRooms=[];
    el('browser-panel').options.length=0;
    el('browser-rooms').textContent='';
    m.panels.forEach(function(p){
      node(el('browser-panel'),'option',p.title+' · '+p.id).value=p.id;
    });
    m.room_options.forEach(function(r){
      var box=choice(el('browser-rooms'),r.title,'',false);
      box.onchange=function(){
        selectedRooms=selectedRooms.filter(function(id){return id!==r.id;});
        if(box.checked)selectedRooms.push(r.id);
      };
    });
  }
  el('new-browser').onsubmit=function(event){
    event.preventDefault();
    try{localStorage.setItem('wb-storage-test','1');localStorage.removeItem('wb-storage-test');}
    catch(e){note('browser-result','Разрешите хранение данных сайта.',true);return;}
    if(!confirm('Сохранить новый профиль в конфигурации и назначить этому браузеру?'))return;
    ext('register',{revision:model.revision,title:el('browser-title').value.trim(),
      panel:el('browser-panel').value,rooms:selectedRooms,notifications:el('browser-notify').checked},function(r){
      assignBrowser(r.id);
      ext('voice',null,render,'status');
    },'browser-result',this.querySelector('button'));
  };
  (function(){
    var cue=window.wbVoiceCue,box=el('voice-diagnostic'),button=el('voice-probe'),log=el('voice-events');
    var Speech=window.SpeechRecognition||window.webkitSpeechRecognition, active, timer, closing=false;
    var Audio=window.AudioContext||window.webkitAudioContext,level;
    var check=el('level-check'),meter=el('level-meter'),status=el('level-note');
    el('level-test').hidden=!(Audio&&navigator.mediaDevices&&navigator.mediaDevices.getUserMedia);
    function stopTracks(stream){
      stream.getTracks().forEach(function(track){track.stop();});
    }
    function finishLevel(message){
      if(!level)return;
      var job=level;
      level=null;
      clearTimeout(job.timeout);clearInterval(job.interval);
      if(job.stream)stopTracks(job.stream);
      if(job.ctx)try{job.ctx.close().catch(function(){});}catch(ignore){}
      check.textContent='Проверить уровень · 3 с';
      status.textContent=message;
      info();
    }
    check.onclick=function(){
      if(level){finishLevel('Проверка отменена.');return;}
      if(active||(cue&&cue.busy()))return;
      if(cue)cue.dispose();
      var job=level={},peak=-90;
      button.disabled=true;
      check.textContent='Отменить проверку';
      status.textContent='Запрашиваю доступ к микрофону…';
      meter.value=-90;
      function error(e){
        if(level===job)finishLevel('Не удалось измерить уровень · '+e.name);
      }
      job.timeout=setTimeout(function(){
        if(level===job)finishLevel('Нет ответа от аудиосистемы.');
      },15000);
      try{
        var ctx=job.ctx=new Audio();
        ctx.resume().catch(error);
        navigator.mediaDevices.getUserMedia({audio:true}).then(function(stream){
          if(level!==job){stopTracks(stream);return;}
          job.stream=stream;
          var analyser=ctx.createAnalyser();
          ctx.createMediaStreamSource(stream).connect(analyser);
          var samples=new Float32Array(analyser.fftSize),start=ctx.currentTime;
          status.textContent='Говорите · проверка уровня без распознавания';
          job.interval=setInterval(function(){
            if(level!==job)return;
            analyser.getFloatTimeDomainData(samples);
            var max=0;
            for(var i=0;i<samples.length;i++)max=Math.max(max,Math.abs(samples[i]));
            meter.value=Math.max(-90,Math.round(20*Math.log(max||0.000001)/Math.LN10));
            peak=Math.max(peak,meter.value);
          },60);
          clearTimeout(job.timeout);
          job.timeout=setTimeout(function(){
            if(level!==job)return;
            var track=stream.getAudioTracks()[0];
            finishLevel('Пик '+(peak===-90?'≤ ':'')+peak+' dBFS · '+ctx.state+
              ' · '+(track?(track.muted?'muted':track.readyState):'нет дорожки')+
              (ctx.currentTime===start?' · аудиочасы стоят':peak===-90?' · сигнал не обнаружен':''));
          },3000);
        }).catch(error);
      }catch(e){error(e);}
    };
    function info(){
      var last='Нет данных';
      try{
        last=localStorage.getItem('wb-voice-stage')||last;
        var rows=JSON.parse(localStorage.getItem('wb-voice-timing'));
        el('voice-timing').textContent=Array.isArray(rows)?rows.slice(0,4).join('\n\n'):'Нет попыток';
      }catch(ignore){}
      el('voice-environment').textContent=(window.isSecureContext?'Защищённый контекст':'Нет защищённого контекста')+
        ' · '+(Speech?'Распознавание поддерживается':'Нет SpeechRecognition')+
        ' · '+(navigator.standalone?'Ярлык iOS':'Браузер')+
        ' · Последняя попытка с панели здесь — '+last;
      button.disabled=!!level||closing||!Speech||!window.isSecureContext;
      el('voice-permission').textContent='Браузер не сообщает статус разрешения.';
      try{
        navigator.permissions.query({name:'microphone'}).then(function(p){
          el('voice-permission').textContent='Доступ к микрофону — '+
            ({granted:'разрешён',denied:'заблокирован',prompt:'браузер запросит разрешение'})[p.state]+
            '. Доступ к распознаванию речи проверяется отдельно.';
        },function(){});
      }catch(ignore){}
    }
    function finish(reason,ended){
      if(cue)cue.cancel();
      var rec=active;
      active=null;closing=false;clearTimeout(timer);
      if(rec&&!ended)try{rec.abort();}catch(ignore){}
      check.disabled=false;
      button.textContent='Проверить распознавание';
      if(reason)node(log,'div',reason);
      if(box.open)info();
    }
    box.ontoggle=function(){if(box.open)info();else{finishLevel('Проверка отменена.');finish();if(cue)cue.dispose();}};
    function openDiagnostic(){
      if(location.hash!=='#voice-diagnostic')return;
      box.open=true;
      info();
      box.scrollIntoView();
    }
    window.addEventListener('hashchange',openDiagnostic);
    openDiagnostic();
    function stopRecording(){
      var rec=active;
      if(!rec||button.disabled)return;
      clearTimeout(timer);
      closing=true;button.disabled=true;
      button.textContent='Распознаю…';
      node(log,'div','Запрошена остановка. Жду текст…');
      timer=setTimeout(function(){
        if(active===rec)finish('Нет ответа службы речи. Повторите проверку.');
      },10000);
      try{rec.stop();}catch(ignore){finish('Не удалось остановить запись. Повторите проверку.');}
    }
    button.onclick=function(){
      if(cue&&cue.busy()){finish('Проверка отменена.');return;}
      if(active){stopRecording();return;}
      if(level)return;
      check.disabled=true;
      el('dictation-test').hidden=true;
      log.textContent='';el('voice-heard').textContent='';
      var started=Date.now();
      function step(text){node(log,'div',((Date.now()-started)/1000).toFixed(1)+' с · '+text);}
      var settled=false;
      function awaitEnd(){
        settled=closing=true;
        button.disabled=true;
        button.textContent='Завершаю сеанс…';
        clearTimeout(timer);
        timer=setTimeout(function(){
          if(active===rec)finish('Нет события end за 3 с. Сеанс сброшен.');
        },3000);
      }
      function fail(code,startFailed){
        el('dictation-test').hidden=false;
        var tips={
          'not-allowed':'Проверьте разрешение на микрофон для сайта и браузера.',
          'service-not-allowed':'Браузер запретил службу речи. На iPhone проверьте Siri.',
          'audio-capture':'Микрофон недоступен или занят.',
          'network':'Проверьте доступ к службе речи через интернет.',
          'no-speech':'Речь не обнаружена. Скажите фразу после начала записи.',
          'language-not-supported':'Выберите другой язык.',
          'aborted':'Браузер прервал сеанс. Попробуйте диктовку с клавиатуры.'
        };
        step(code);
        var tip=Object.prototype.hasOwnProperty.call(tips,code)?tips[code]:'Повторите в обычной вкладке браузера.';
        if(startFailed){finish(tip,true);return;}
        node(log,'div',tip);
        awaitEnd();
      }
      var rec,lang=el('language').value==='en'?'en-US':'ru-RU';
      if(cue&&cue.enabled()){
        step('Подготовка микрофона');
        button.textContent='Отменить';
        cue.play(lang,startProbe,function(){finish('Не удалось освободить звук. Повторите запуск.');},step);
      }else startProbe();
      function startProbe(){
        try{
          rec=active=new Speech();
          rec.lang=lang;
          rec.continuous=false;rec.interimResults=true;
          step('Запрос микрофона · '+rec.lang);
          button.textContent='Остановить и распознать';
          rec.onstart=function(){if(active===rec)step('Распознавание началось');};
          rec.onaudiostart=function(){if(active===rec)step('Началась запись звука');};
          rec.onsoundstart=function(){if(active===rec)step('Обнаружен звук');};
          rec.onspeechstart=function(){if(active===rec)step('Обнаружена речь');};
          rec.onaudioend=function(){if(active===rec)step('Запись звука завершена');};
          rec.onerror=function(e){if(active===rec&&!settled)fail(e.error);};
          rec.onnomatch=function(){if(active===rec&&!settled)fail('no-speech');};
          rec.onend=function(){
            if(active!==rec)return;
            step('end · Сеанс завершён');
            if(!settled)el('dictation-test').hidden=false;
            finish(settled?'':'Нет итогового текста.',true);
          };
          rec.onresult=function(e){
            if(active!==rec||settled)return;
            var row=e.results[e.resultIndex||0];
            if(!row||!row[0])return;
            var text=row[0].transcript.trim();
            if(row.isFinal===false){
              el('voice-heard').textContent=text?'Черновик «'+text+'»':'';
              return;
            }
            if(!text){fail('no-speech');return;}
            el('voice-heard').textContent='Распознано «'+text+'»';
            step('Получен текст. Команда не отправлена.');awaitEnd();
          };
          timer=setTimeout(stopRecording,30000);
          rec.start();
        }catch(e){fail(e.name==='NotAllowedError'?'not-allowed':e.name,true);}
      }
    };
    function cancel(){
      finishLevel('Проверка отменена.');
      if(active||(cue&&cue.busy()))finish('Проверка остановлена.');
      if(cue)cue.dispose();
      el('dictation-test').querySelector('input').value='';
      el('dictation-test').hidden=true;
      el('voice-heard').textContent='';
    }
    document.addEventListener('visibilitychange',function(){if(document.hidden)cancel();});
    window.addEventListener('pagehide',cancel);
    el('voice-toggle').addEventListener('click',cancel);
    el('exit').addEventListener('click',cancel);
  }());
  function modeUI(){
    var mode=el('voice-mode').value;
    el('voice-keys').hidden=mode!=='control';
    el('panel-warning').hidden=mode!=='panel';
    el('access-screen').hidden=mode!=='control'||model.mode!=='control';
  }
  el('voice-mode').onchange=modeUI;
  function render(m){
    registration(m);
    el('profile').options.length=0;
    var current='';
    try{current=localStorage.getItem('wb-display-id');}catch(ignore){}
    m.screens.forEach(function(s){
      var opt=node(el('profile'),'option',s.title+' · '+s.panel);
      if(s.id===current)opt.selected=true;
    });
    model=m;scope();
    el('voice-toggle').disabled=false;
    el('voice-mode').value=m.mode;modeUI();
    el('language').value=m.language;
    el('recognition').value=m.recognition;
    el('speak').checked=m.speak;
    el('filter').value='';
    el('voice-links').textContent=el('panels').textContent=el('devices').textContent='';
    badge('voice-state',m.mode==='off'?'Отключён':m.mode==='preview'?'Проверка':(m.mode==='panel'||m.key)?'Управление':'Нужен ключ',m.mode!=='off');
    panels=m.panels.map(function(p){
      var row=node(el('panels'),'div','','row');
      var box=choice(row,p.title,p.id+(p.interactive?'':' · только просмотр'),p.interactive&&p.selected);
      box.disabled=!p.interactive;
      var button=choice(row,'Микрофон справа внизу','',p.button);
      button.parentNode.hidden=!box.checked;
      box.onchange=function(){button.parentNode.hidden=!box.checked;if(box.checked)button.checked=true;filter();};
      if(m.mode!=='off'&&box.checked&&(m.mode!=='control'||m.key)){
        var a=node(el('voice-links'),'a','Открыть · '+p.title+' ›');
        a.href=encodeURIComponent(p.id)+'.html';
      }
      return {id:p.id,box:box,button:button};
    });
    devices=m.devices.map(function(d){
      var row=node(el('devices'),'div','','row');
      var box=choice(row,d.title,[d.room,d.type,d.id].filter(Boolean).join(' · '),d.selected);
      box.onchange=filter;
      return {item:d,box:box,row:row};
    });
    filter();
    el('issue').hidden=m.external||m.schema!==4;
    el('issue').textContent=m.key?'Сменить ключ Voice':'Создать ключ Voice';
    note('key-state',m.schema!==4?'Для управления нужна схема 4.':m.external?'Ключ задан в службе WB_VOICE_TOKEN.':
      m.key?'При смене ключа доступ браузеров потребуется разрешить заново.':'Для проверки ключ не нужен. Для отправки создайте его отдельно.');
  }
  el('voice-toggle').onclick=function(){
    el('voice').hidden=!el('voice').hidden;
    this.setAttribute('aria-expanded',String(!el('voice').hidden));
    this.textContent=el('voice').hidden?'Настроить Voice':'Свернуть настройки';
  };
  el('issue').onclick=function(){
    if(!confirm('Создать новый ключ Voice сейчас? Это отдельная операция, старый ключ перестанет работать.'))return;
    ext('key','rotate',function(r){
      el('receipt').hidden=false;el('issued').value=r.issued;
      el('issue').textContent='Сменить ключ Voice';
      note('key-state','Ключ создан. Храните его отдельно от ключа администратора.');
      model.key=true;
    },'voice-result',this);
  };
  el('hide').onclick=function(){el('issued').value='';el('receipt').hidden=true;};
  el('voice').onsubmit=function(e){
    e.preventDefault();
    var settings={revision:model.revision,mode:el('voice-mode').value,recognition:el('recognition').value,
      language:el('language').value,speak:el('speak').checked,panels:[],devices:[],buttons:[]};
    panels.forEach(function(p){
      if(p.box.checked){settings.panels.push(p.id);if(p.button.checked)settings.buttons.push(p.id);}
    });
    devices.forEach(function(d){if(d.visible&&d.box.checked)settings.devices.push(d.item.id);});
    if(settings.mode==='control'&&!model.key){note('voice-result','Сначала создайте ключ Voice.',true);return;}
    if(settings.mode==='panel'&&model.mode!=='panel'&&!confirm(el('panel-warning').textContent))return;
    if(!confirm('Опубликовать Voice? '+el('voice-mode').selectedOptions[0].text+
      '\nПанели · '+settings.panels.join(', ')+'\nУстройств · '+settings.devices.length+
      '\nБудут сохранены только выбранные панели и устройства.'))return;
    ext('save',settings,function(r){
      ext('voice',null,function(m){
        render(m);
        note('voice-result',r.changed?'Опубликовано. Обновите открытые панели.':'Изменений нет.');
      },'voice-result',el('save'));
    },'voice-result',el('save'));
  };
  el('refresh').onclick=services;
  el('signin').onsubmit=function(e){
    e.preventDefault();
    if(lan&&!confirm('HTTP не шифрует ключ и сеанс. Войти в доверенной сети?'))return;
    if(!window.isSecureContext&&!lan){note('status','Для входа откройте страницу через HTTPS или SSH-туннель на localhost.',true);return;}
    epoch++;start(el('admin').value.trim());
  };
  var voskPoll,voskRequest;
  el('vosk-pick').onclick=function(){el('vosk-file').click();};
  el('vosk-file').onchange=function(){
    var file=this.files[0],ticket=epoch,bar=el('vosk-progress'),offset=0,upload_id='';
    this.value='';
    if(!file||voskRequest)return;
    if(file.size!==bar.max){
      note('vosk-status','Нужен оригинальный vosk-ru.zip (50 366 579 байт). Не распаковывайте его.',true);
      return;
    }
    clearTimeout(voskPoll);
    function done(error){
      voskRequest=null;
      el('vosk-pick').disabled=el('vosk-action').disabled=false;
      bar.hidden=true;
      if(error)note('vosk-status',error,true);
      else voskState(null);
    }
    function send(){
      var x=voskRequest=new XMLHttpRequest(),end=Math.min(offset+524288,file.size);
      bar.value=offset;
      note('vosk-status',end===file.size?'Проверяю архив и устанавливаю…':'Передано на WB · '+Math.floor(100*offset/file.size)+' %');
      x.open('POST','extensions');
      x.timeout=90000;
      x.setRequestHeader('Content-Type','application/octet-stream');
      x.setRequestHeader('X-WB-Editor','1');
      x.setRequestHeader('X-WB-Session','1');
      x.setRequestHeader('X-Vosk-Offset',String(offset));
      if(upload_id)x.setRequestHeader('X-Vosk-Upload',upload_id);
      x.onloadend=function(){
        if(ticket!==epoch||x!==voskRequest)return;
        var r;
        try{r=JSON.parse(x.responseText);}catch(ignore){}
        if(x.status===403)return done('Сеанс истёк. Войдите заново и повторите загрузку.');
        if(x.status!==200||!r||r.offset!==end||!r.upload_id||r.ready!==(end===file.size)){
          return done(r&&r.error&&r.error.message||'Ошибка загрузки. Обновите страницу и проверьте установку.');
        }
        upload_id=r.upload_id;offset=end;
        if(r.ready)done();else send();
      };
      x.send(file.slice(offset,end));
    }
    bar.hidden=false;
    el('vosk-pick').disabled=el('vosk-action').disabled=true;
    send();
  };
  function voskState(value){
    var button=el('vosk-action'), ticket=epoch;
    clearTimeout(voskPoll);
    ext('vosk',value,function(r){
      el('vosk-local').hidden=!!r.ready||!!r.progress;
      button.disabled=!!r.progress;
      button.textContent=r.ready?'Удалить Vosk с WB':'Установить автоматически';
      button.className=r.ready?'minor':'';
      el('vosk-open').hidden=!r.ready;
      el('vosk-link').href=r.ready?'vosk':'#vosk-setup';
      el('vosk-link').textContent=r.ready?'Открыть стенд Vosk ›':'Vosk · установить на WB ›';
      el('vosk-access').textContent=r.ready?'Модель установлена. Для проверки вход не требуется.':'Для установки нужно 150 МБ свободного места на WB.';
      note('vosk-status',r.problem||r.progress,!!r.problem);
      if(r.progress)voskPoll=setTimeout(function(){if(ticket===epoch)voskState(null);},2500);
      button.onclick=function(){
        var text=r.ready?'Удалить библиотеку и модель Vosk с WB? Кэш телефона сохранится.':'Загрузить Vosk на WB с GitHub Releases (около 50 МБ)? При сбое будут использованы официальные источники и зеркала.';
        if(confirm(text))voskState({action:r.ready?'remove':'install',confirm:true});
      };
    },'vosk-status',button);
  }
  function start(value){
    admin=value;
    ext('session',null,function(r){
      admin='';el('admin').value='';
      setTimeout(function(){location.reload();},Math.min(2147483000,r.seconds*1000+1000));
      el('login').hidden=true;
      el('session').hidden=false;
      if(window.isSecureContext){el('vosk-tools').hidden=false;voskState(null);}
      if(location.hash==='#vosk-setup')el('vosk-setup').scrollIntoView();
      runtime(r);
      ext('voice',null,render,'status');
      services();
      el('ota-box').hidden=false;
      ota(null,el('ota-refresh'));
      if(location.hash==='#fleet')el('fleet').scrollIntoView();
    },'status',el('signin').querySelector('button'));
    admin='';if(value)el('admin').value='';
  };
  if(lan)note('login-note','Локальный HTTP. Ключ и сеанс передаются без шифрования.',true);
  if(!window.isSecureContext&&!lan){
    note('login-note','Вход по HTTP для этой сети выключен. См. инструкцию «Локальная сеть» или используйте HTTPS. Плитки и текстовые команды в режиме панели работают без входа.',true);
    el('admin').disabled=true;
    el('signin').querySelector('button').disabled=true;
  }
  else start('');
  function logout(){
    if(voskRequest){var pending=voskRequest;voskRequest=null;pending.abort();}
    el('vosk-pick').disabled=false;el('vosk-progress').hidden=true;
    clearTimeout(voskPoll);el('vosk-tools').hidden=true;
    el('more-logs').hidden=true;el('extra-logs').textContent='';
    el('ota-box').hidden=true;el('ota-list').textContent='';
    epoch++;el('bridge-box').hidden=true;el('bridge-list').textContent='';el('tls-info').hidden=true;el('services').textContent='';el('ops-help').hidden=true;admin='';el('admin').value='';
    el('hide').click();el('hide-client').click();
    el('session').hidden=el('voice').hidden=el('mcp').hidden=true;
  }
  el('exit').onclick=function(){ext('logout',null,function(){
    try{localStorage.setItem('wb-admin-logout',String(Date.now()));}catch(ignore){}
    logout();if(document.body.getAttribute('data-policy')==='legacy')location.reload();else location.replace('./');
  },'status');};
  window.addEventListener('pagehide',logout);
  window.addEventListener('pageshow',function(e){if(e.persisted)location.reload();});
}());
