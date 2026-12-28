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
    if(english()){
      words={true:'on',false:'off',open:'open',close:'close',stop:'stop'};
      return [item.room,item.title,words[v]||String(v)+' '+item.unit].filter(Boolean).join(' · ');
    }
    return (item.room ? item.room+' · ' : '') + item.title+' · '+data.dictionary.labels[item.action]+
      ' — '+(words[v] || String(v).replace('.', ',')+' '+item.unit);
  }
  function nonce(){
    var bytes=window.crypto.getRandomValues(new Uint8Array(16)), s='';
    for(var i=0;i<bytes.length;i++) s+=('0'+bytes[i].toString(16)).slice(-2);
    return s;
  }
  var client='', screen='';
  try{screen=localStorage.getItem('wb-display-id')||'';}catch(ignore){}
  var embedded = window.parent !== window && /[?&]sheet=1(&|$)/.test(location.search);
  function tell(message){if(embedded) window.parent.postMessage(message,location.origin);}
  if(embedded){
    document.body.className='sheet';
    ['input','click','touchstart','keydown'].forEach(function(event){
      document.addEventListener(event,function(){tell('voice-active');},true);
    });
  }
  var listen=el('listen'), locale=el('locale'), sound=el('speak'), notice=el('notice');
  var Speech=window.SpeechRecognition||window.webkitSpeechRecognition, active=null, timer, initialized=false;
  var synth=window.speechSynthesis, spoken=false;
  function english(){return locale.value==='en';}
  function language(){return english()?'en-US':'ru-RU';}
  function silence(){
    if(spoken){synth.cancel();spoken=false;}
  }
  function say(text){
    if(!sound.checked||!synth||!data||active||document.hidden)return;
    try{
      silence();
      var utterance=new SpeechSynthesisUtterance(text);
      utterance.lang=language();
      synth.speak(utterance);spoken=true;
    }catch(ignore){}
  }
  function resetSpeech(){
    var session=active;
    active=null;clearTimeout(timer);el('go').disabled=false;
    listen.setAttribute('aria-pressed','false');
    listen.setAttribute('aria-label',english()?'Start listening':'Начать запись');
    if(session)try{session.abort();}catch(ignore){}
  }
  function configure(){
    if(!initialized){
      locale.value=data.voice_language || (/[?&]lang=en(&|$)/.test(location.search)?'en':
        /[?&]lang=ru(&|$)/.test(location.search)?'ru':data.language||'ru');
      sound.checked=data.speak && !!synth;
      initialized=true;
    }
    el('sound').hidden=!synth || !window.SpeechSynthesisUtterance;
    document.querySelector('h1').textContent=english()?'Voice control':'Голосовое управление';
    listen.hidden=data.recognition!=='browser'||!Speech||!window.isSecureContext;
    resetSpeech();
    notice.textContent=data.recognition!=='browser'?'':listen.hidden?
      'Микрофон недоступен. Нужны HTTPS и поддержка речи браузером. Введите текст.':
      'Браузер может отправить аудио в облако для распознавания.';
    if(english() && data.recognition==='browser')notice.textContent=listen.hidden?
      'Use HTTPS and a supported browser, or type a command.':'Your browser may process audio in the cloud.';
    input.placeholder=english()?'Turn on the light':'Включи свет';
    el('go').textContent=english()?'Check':'Проверить';
    el('examples').textContent='';
    (english()?['Turn on the light','Close curtains in bedroom','Set light to 40 percent']:data.dictionary.examples)
      .forEach(function(s){card(el('examples'),s,function(){input.value=s;input.oninput();input.focus();});});
  }
  function stop(){
    if(!active)return;
    var session=active;
    clearTimeout(timer);
    timer=setTimeout(function(){if(session===active){resetSpeech();notice.textContent='Нет результата. Повторите или введите текст.';}},3000);
    notice.textContent='Завершаю распознавание…';
    try{session.stop();}catch(ignore){resetSpeech();notice.textContent='Введите команду текстом.';}
  }
  listen.onclick=function(){
    if(active){stop();return;}
    if(!data || listen.hidden)return;
    input.oninput();
    var session;
    try{
      session=active=new Speech();
      session.lang=language();session.continuous=false;session.interimResults=false;
      session.onresult=function(e){
        if(active!==session)return;
        var result=e.results[e.resultIndex||0];
        if(!result||!result.isFinal||!result[0])return;
        var phrase=result[0].transcript.trim();
        resetSpeech();
        if(!phrase||phrase.length>200){notice.textContent='Скажите одну короткую команду.';return;}
        input.value=phrase;
        tell('voice-active');
        load(true);
      };
      session.onerror=function(e){
        if(active!==session)return;
        resetSpeech();
        notice.textContent=(e.error==='not-allowed'||e.error==='service-not-allowed')?
          'Нет доступа к микрофону. Введите текст.':'Не удалось распознать речь. Повторите или введите текст.';
      };
      session.onend=function(){
        if(active===session){resetSpeech();notice.textContent='Не расслышал. Повторите или введите текст.';}
      };
      listen.setAttribute('aria-pressed','true');listen.setAttribute('aria-label','Остановить запись');
      notice.textContent='Слушаю… Нажмите микрофон ещё раз для остановки.';
      el('go').disabled=true;
      timer=setTimeout(stop,15000);
      session.start();
    }catch(ignore){resetSpeech();notice.textContent='Микрофон недоступен. Введите текст.';}
  };
  sound.onchange=silence;
  locale.onchange=function(){input.oninput();if(data)configure();};
  function dismiss(){resetSpeech();silence();serial++;out.textContent='';}
  document.addEventListener('keydown',function(e){if(e.key==='Escape'){dismiss();tell('voice-close');}});
  window.addEventListener('pagehide',dismiss);
  document.addEventListener('visibilitychange',function(){
    if(document.hidden)dismiss();else load(false);
  });
  function controls(items){
    if(data.mode!=='control'||!items.length)return;
    if(!window.isSecureContext || !window.fetch){
      card(out,'Для отправки откройте панель через HTTPS.');return;
    }
    var key=document.createElement('input'), note=document.createElement('p');
    key.type='password';key.autocomplete='off';key.placeholder='Ключ управления Voice';
    if(!data.trusted){
      var details=document.createElement('details'), summary=document.createElement('summary');
      summary.textContent='Разовый доступ по ключу';
      details.appendChild(summary);details.appendChild(key);out.appendChild(details);
      note.textContent='Для постоянного доступа откройте «Расширения → Доступ этого браузера».';
    }
    out.appendChild(note);
    var ticket=serial, button=document.createElement('button');
    button.textContent=data.trusted&&data.quick&&items.length===1&&items[0].action==='set_power'?'Отправить команду':'Подготовить команду';out.appendChild(button);
    if(!client)client=nonce();
    var body={revision:data.revision,actions:items.map(function(item){
      return {uid:item.id,name:item.action,args:item.args};
    })};
    if(screen)body.screen=screen;
    function post(path,payload){
      return fetch('../api/voice/panels/'+name+'/'+path,{
        method:'POST',redirect:'error',cache:'no-store',
        headers:{'X-WB-Editor':'1','X-Voice-Browser':data.trusted?'1':'0','X-Voice-Key':key.value,'X-Voice-Client':client,'Content-Type':'application/json'},
        body:JSON.stringify(payload)
      }).then(function(r){
        if(!r.ok)throw Error(String(r.status));
        return r.json();
      });
    }
    function failed(err){
      if(ticket!==serial)return;
      key.value='';button.disabled=true;
      say(english()?'Check the device':'Проверьте состояние устройства.');
      note.textContent=err.message==='403'?'Проверьте ключ и разрешения.':
        err.message==='409'?'План устарел. Проверьте фразу заново.':
        err.message==='503'?'Нет связи с MQTT.':
        'Результат неизвестен. Проверьте состояние устройств. Автоповтора нет.';
    }
    button.onclick=function(){
      if(ticket!==serial)return;
      if(!data.trusted&&!key.value){details.open=true;key.focus();return;}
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
            if(ticket!==serial)return;
            say(result.status==='sent'?(english()?'Sent. State unconfirmed':'Отправлено. Состояние не подтверждено'):
                (english()?'Check the devices':'Проверьте устройства. Результат неизвестен'));
            note.textContent=result.results.map(function(row){
              return row.uid+' · '+(row.status==='sent'?'отправлено, состояние не подтверждено':
                row.status==='skipped'?'пропущено':'результат неизвестен');
            }).join(' / ');
          }).catch(function(err){clearTimeout(timeout);failed(err);});
        };
        if(data.trusted&&data.quick&&items.length===1&&items[0].action==='set_power'&&
           data.elements.some(function(d){return d.id===items[0].id&&d.type==='switch';}))button.click();
      }).catch(failed);
    };
  }
  function check() {
    var r = parseVoice(input.value, data, locale.value), choose = r.status === 'ambiguous';
    out.textContent = english()?(choose?'Which device?':r.reason?'No match. Check the command and room.':'Check command'):
      r.reason || (choose ? 'Уточните устройство' : 'Результат проверки · '+r.items.length);
    r.items.forEach(function(item) {
      card(out, display(item)+(choose?' · '+item.id:''), choose ? function(){
        out.textContent = 'Выбрано для проверки';
        card(out, display(item));
        controls([item]);
      } : null);
    });
    if(r.status==='ready')controls(r.items);
    say(english()?(choose?'Which device?':r.items.length?'Check the command':'Please rephrase'):
      choose?'Уточните устройство':r.reason||'Проверьте команду. Устройств '+r.items.length);
  }
  function load(test) {
    var request = new XMLHttpRequest(), ticket = ++serial;
    el('go').disabled=true;
    listen.hidden=true;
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
      configure();
      var scope=data.context ? data.context.map(function(r){return data.rooms[r];}).join(', ') : '';
      var preview=data.mode==='preview';
      if(embedded || english())el('explain').textContent=english()?
        (preview?'Preview only':'Key and confirmation required'):(preview?'Проверка без отправки':'Нужны ключ и подтверждение');
      if(data.trusted)el('explain').textContent=english()?'Authorized screen':'Экран авторизован';
      if(data.context)el('explain').textContent+=' · '+(scope||(english()?'Specify a room':'Укажите комнату'));
      out.textContent = data.elements.length ? '' : 'Нет доступных устройств. Проверьте ID, названия и каналы управления.';
      if (test && data.elements.length) check();
    };
    request.send();
  }
  input.oninput = function(){resetSpeech();silence();serial++;if(data && listen.hidden && data.recognition==='browser' && Speech && window.isSecureContext)configure();out.textContent='';el('go').disabled=false;};
  el('test').onsubmit = function(e){e.preventDefault();if(!active){silence();load(true);}};
  window.onpageshow = function(e){if(e.persisted) load(false);};
  load(false);
}());
