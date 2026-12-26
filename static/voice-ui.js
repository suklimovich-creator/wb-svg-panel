(function(){
  'use strict';
  function el(id){return document.getElementById(id);}
  var name = location.pathname.split('/').pop(), input = el('phrase'), out = el('result');
  var data, serial = 0;
  el('back').href = '../' + name + '.html';
  function card(parent, text, click) {
    var b = document.createElement(click ? 'button' : 'article');
    b.textContent = text;
    if (click) { b.className = 'option'; b.onclick = click; }
    parent.appendChild(b);
  }
  function display(item) {
    var key = Object.keys(item.args)[0], v = item.args[key];
    var words = {true:'включить',false:'выключить',open:'открыть',close:'закрыть',stop:'остановить'};
    return (item.room ? item.room+' · ' : '') + item.title+' · '+data.dictionary.labels[item.action]+
      ' — '+(words[v] || String(v).replace('.', ',')+' '+item.unit)+' · '+item.id;
  }
  function nonce(){
    var bytes=window.crypto.getRandomValues(new Uint8Array(16)), s='';
    for(var i=0;i<bytes.length;i++) s+=('0'+bytes[i].toString(16)).slice(-2);
    return s;
  }
  var client='', screen='';
  try{screen=localStorage.getItem('wb-display-id')||'';}catch(ignore){}
  function controls(items){
    if(data.mode!=='control'||!items.length)return;
    if(!window.isSecureContext || !window.fetch){
      card(out,'Для отправки откройте панель через HTTPS.');return;
    }
    var key=document.createElement('input'), note=document.createElement('p');
    key.type='password';key.autocomplete='off';key.placeholder='Ключ управления Voice';
    out.appendChild(key);out.appendChild(note);
    var ticket=serial, button=document.createElement('button');
    button.textContent='Подготовить команду';out.appendChild(button);
    if(!client)client=nonce();
    var body={revision:data.revision,actions:items.map(function(item){
      return {uid:item.id,name:item.action,args:item.args};
    })};
    if(screen)body.screen=screen;
    function post(path,payload){
      return fetch('../api/voice/panels/'+name+'/'+path,{
        method:'POST',redirect:'error',cache:'no-store',
        headers:{'X-WB-Editor':'1','X-Voice-Key':key.value,'X-Voice-Client':client,'Content-Type':'application/json'},
        body:JSON.stringify(payload)
      }).then(function(r){
        if(!r.ok)throw Error(String(r.status));
        return r.json();
      });
    }
    function failed(err){
      key.value='';button.disabled=true;
      note.textContent=err.message==='403'?'Проверьте ключ и разрешения.':
        err.message==='409'?'План устарел. Проверьте фразу заново.':
        err.message==='503'?'Нет связи с MQTT.':
        'Результат неизвестен. Проверьте состояние устройств. Автоповтора нет.';
    }
    button.onclick=function(){
      if(ticket!==serial||!key.value)return;
      button.disabled=true;key.disabled=true;
      post('plan',body).then(function(plan){
        if(ticket!==serial)return;
        note.textContent='Команда проверена. Подтвердите в течение '+plan.seconds+' с.';
        button.textContent='Выполнить · '+plan.devices.length;button.disabled=false;
        button.onclick=function(){
          if(ticket!==serial||button.disabled)return;
          if((items.length>1 || items[0].action!=='set_power') &&
              !window.confirm(items.map(display).join('\n')+'\nВыполнить?'))return;
          button.disabled=true;
          note.textContent='Отправка…';
          var timeout=setTimeout(function(){failed(Error('timeout'));},10000);
          post('execute',{plan_id:plan.plan_id,request_id:nonce()}).then(function(result){
            clearTimeout(timeout);key.value='';
            note.textContent=result.results.map(function(row){
              return row.uid+' · '+(row.status==='sent'?'отправлено, состояние не подтверждено':
                row.status==='skipped'?'пропущено':'результат неизвестен');
            }).join(' / ');
          }).catch(function(err){clearTimeout(timeout);failed(err);});
        };
      }).catch(failed);
    };
  }
  function check() {
    var r = parseVoice(input.value, data), choose = r.status === 'ambiguous';
    out.textContent = r.reason || (choose ? 'Уточните устройство' : 'Результат проверки · '+r.items.length);
    r.items.forEach(function(item) {
      card(out, display(item), choose ? function(){
        out.textContent = 'Выбрано для проверки';
        card(out, display(item));
        controls([item]);
      } : null);
    });
    if(r.status==='ready')controls(r.items);
  }
  function load(test) {
    var request = new XMLHttpRequest(), ticket = ++serial;
    out.textContent = 'Проверяю каталог…';
    request.open('GET','../api/voice/panels/'+name+'/catalog'+(screen?'?screen='+encodeURIComponent(screen):''));
    request.timeout = 10000;
    request.onloadend = function(){
      if (ticket !== serial) return;
      el('go').disabled = false;
      el('devices').textContent = el('examples').textContent = '';
      el('count').textContent = 'Доступные устройства';
      data = null;
      if (request.status === 200) {
        try {data = JSON.parse(request.responseText);} catch(ignore){}
      }
      if (!data || data.schema !== 1 || (data.mode !== 'preview' && data.mode !== 'control')) {
        out.textContent = 'Каталог недоступен. Проверьте связь и настройки VOICE.'; return;
      }
      el('explain').textContent=data.mode==='control'?
        'Текст обрабатывается в браузере. Для отправки нужны ключ и подтверждение.':
        'Только разбор текста на этом устройстве. Команды приборам не отправляются.';
      el('count').textContent += ' · '+data.elements.length;
      data.elements.forEach(function(e) {
        card(el('devices'), [data.rooms[e.room] || e.room,e.title].concat(e.aliases).filter(Boolean).join(' · ')+
          ' — '+Object.keys(e.actions).map(function(a){return data.dictionary.labels[a];}).join(', '));
      });
      data.dictionary.examples.forEach(function(s) {
        card(el('examples'),s,function(){input.value=s;input.oninput();input.focus();});
      });
      out.textContent = data.elements.length ? '' : 'Нет доступных устройств. Проверьте ID, названия и каналы управления.';
      if (test && data.elements.length) check();
    };
    request.send();
  }
  input.oninput = function(){serial++;out.textContent='';el('go').disabled=false;};
  el('test').onsubmit = function(e){e.preventDefault();load(true);};
  window.onpageshow = function(e){if(e.persisted) load(false);};
  load(false);
}());
