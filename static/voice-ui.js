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
  function check() {
    var r = parseVoice(input.value, data), choose = r.status === 'ambiguous';
    out.textContent = r.reason || (choose ? 'Уточните устройство' : 'Результат проверки · '+r.items.length);
    r.items.forEach(function(item) {
      card(out, display(item), choose ? function(){
        out.textContent = 'Выбрано для проверки';
        card(out, display(item));
      } : null);
    });
  }
  function load(test) {
    var request = new XMLHttpRequest(), ticket = ++serial;
    out.textContent = 'Проверяю каталог…';
    request.open('GET','../api/voice/panels/'+name+'/catalog');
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
      if (!data || data.schema !== 1 || data.mode !== 'preview') {
        out.textContent = 'Каталог недоступен. Проверьте связь и настройки VOICE.'; return;
      }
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
