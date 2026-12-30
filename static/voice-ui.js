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
    if(item.action==='run_scene')return [item.room,english()?'Run scene':'Запустить сцену',item.title].filter(Boolean).join(' · ');
    var key = Object.keys(item.args)[0], v = item.args[key];
    if(item.action==='close_valve')return [item.room,item.title,english()?'Close valve':'Закрыть кран'].filter(Boolean).join(' · ');
    if(item.option)v=item.option;
    if(item.turnOn)return [item.room,item.title,(english()?'Turn on at ':'Включить на ')+v+'%'].filter(Boolean).join(' · ');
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
  var thread=el('thread'), past=el('past'), mine=el('mine'), debug=false;
  function showDebug(){
    debug=!embedded;
    try{if(embedded)debug=localStorage.getItem('wb-voice-debug')==='1';}catch(ignore){}
    el('diagnostics').hidden=!debug;
    document.body.classList.toggle('debug',debug);
  }
  showDebug();
  window.addEventListener('storage',function(e){if(e.key==='wb-voice-debug')showDebug();});
  function latest(){
    thread.scrollTop=thread.scrollHeight;
  }
  // Old turns are inert. Never carry credentials or executable controls into history.
  function archive(){
    if(mine.textContent){
      var turn=document.createElement('div'), reply=document.createElement('div');
      turn.appendChild(mine.cloneNode(true)).removeAttribute('id');
      reply.className='reply';
      var pending=out.querySelector('button:not([hidden]):not(.option),input')||out.textContent==='Проверяю каталог…';
      for(var i=0;i<out.childNodes.length;i++){
        var n=out.childNodes[i];
        if(n.nodeType===3||n.nodeName==='ARTICLE'||(!pending&&n.nodeName==='P'))
          reply.appendChild(n.cloneNode(true));
      }
      if(out.querySelector('.choices'))reply.textContent=english()?'No device selected':'Устройство не выбрано';
      else if(pending)reply.textContent=english()?'Not sent':'Команда не отправлена';
      turn.appendChild(reply);past.appendChild(turn);
      if(past.children.length>40)past.removeChild(past.firstChild);
    }
    mine.textContent='';out.textContent='';
  }
  var listen=el('listen'), locale=el('locale'), sound=el('speak'), notice=el('notice');
  var Speech=window.SpeechRecognition||window.webkitSpeechRecognition, active=null, timer, initialized=false;
  if(embedded && window.frameElement)Speech=window.parent.SpeechRecognition||window.parent.webkitSpeechRecognition;
  // Local timing only. Never include a transcript, device name or audio.
  var attempts=[],started,historyKey='wb-voice-timing';
  try{
    var saved=JSON.parse(localStorage.getItem(historyKey));
    if(Array.isArray(saved))attempts=saved.slice(0,4).filter(function(s){return typeof s==='string'&&s.length<1500;});
  }catch(ignore){}
  function showAttempts(){
    el('voice-timing').textContent=attempts.join('\n\n')||'Нет попыток';
  }
  showAttempts();
  function trace(stage){
    if(!started)return;
    var now=new Date();
    attempts[0]+=' · '+(now.getTime()-started)+' '+stage;
    showAttempts();
    try{
      localStorage.setItem(historyKey,JSON.stringify(attempts));
      localStorage.setItem('wb-voice-stage',now.toLocaleString()+' · '+language()+' · '+stage);
    }catch(ignore){}
  }
  function begin(){
    var frame=embedded&&window.frameElement;
    if(!frame||!frame.hasAttribute('data-listen')||!data)return;
    showDebug();
    frame.removeAttribute('data-listen');
    if(!document.hidden&&!listen.hidden&&!active&&data.elements.length)listen.onclick();
  }
  if(embedded){window.voiceBegin=begin;window.voiceCancel=dismiss;}
  var synth=window.speechSynthesis, spoken=false, cue=window.wbVoiceCue;
  function english(){return locale.value==='en';}
  function language(){return english()?'en-US':'ru-RU';}
  function silence(){
    if(spoken){synth.cancel();spoken=false;}
  }
  function say(text){
    if(!sound.checked||!synth||!data||active||(cue&&cue.busy())||document.hidden)return;
    try{
      silence();
      var utterance=new SpeechSynthesisUtterance(text);
      utterance.lang=language();
      synth.speak(utterance);spoken=true;
    }catch(ignore){}
  }
  var dictate=el('dictate'),noWords;
  function clearHint(){
    clearTimeout(noWords);
    dictate.hidden=true;
  }
  dictate.onclick=function(){
    input.oninput();
    input.focus();input.select();
    notice.textContent=english()?'Tap the keyboard microphone.':'Нажмите микрофон на клавиатуре.';
  };
  function resetSpeech(ended){
    clearHint();
    if(cue)cue.cancel();
    var session=active;
    active=null;input.readOnly=false;clearTimeout(timer);listen.disabled=false;el('go').disabled=false;
    listen.setAttribute('aria-pressed','false');
    listen.setAttribute('aria-label',english()?'Start listening':'Начать запись');
    if(session&&!ended)try{trace('abort');session.abort();}catch(ignore){}
  }
  var local=window.panelVoiceLocal;
  function offline(){return local&&!local.settings.hidden&&local.mode.value!=='browser';}
  if(local)local.mode.onchange=function(){input.oninput();if(data)configure();};
  function configure(){
    if(!initialized){
      locale.value=data.voice_language || (/[?&]lang=en(&|$)/.test(location.search)?'en':
        /[?&]lang=ru(&|$)/.test(location.search)?'ru':data.language||'ru');
      sound.checked=data.speak && !!synth;
      initialized=true;
    }
    el('sound').hidden=!synth || !window.SpeechSynthesisUtterance;
    document.querySelector('h1').textContent=english()?'Voice control':'Голосовое управление';
    if(local){
      local.settings.hidden=!!(english()||data.recognition!=='browser'||!window.isSecureContext||
        !window.AudioWorkletNode||!window.WebAssembly||!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia);
      el('local-label').textContent=local.mode.options[local.mode.selectedIndex].text;
      el('local-options').hidden=!offline();
    }
    listen.hidden=data.recognition!=='browser'||(!Speech&&!offline())||!window.isSecureContext;
    resetSpeech();
    notice.textContent=data.recognition!=='browser'?
      (english()?'Text only in Voice settings.':'В настройках Voice выбран только текст.'):
      !window.isSecureContext?
      (english()?'Microphone needs HTTPS. Type or use keyboard dictation.':'На HTTP микрофон панели отключён. Введите текст или используйте диктовку клавиатуры. Для микрофона панели нужен HTTPS.'):
      !Speech?(english()?'Speech recognition is unavailable in this browser.':'Браузер не поддерживает распознавание речи. Введите текст.'):
      (english()?'Speech recognition may need internet.':'Браузер может отправлять звук в облако. Для распознавания может потребоваться интернет.');
    if(offline())notice.textContent=debug?'Vosk · запись остаётся на устройстве.':'';
    else if(!debug&&data.recognition!=='browser')notice.textContent='';
    else if(!debug&&Speech&&window.isSecureContext)notice.textContent=english()?'Browser may use cloud recognition.':'Браузер может распознавать речь в облаке.';
    input.placeholder=english()?'Message':'Команда';
    el('go').textContent=data.panel_access?(english()?'Send':'Отправить'):(english()?'Check':'Проверить');
    el('go').setAttribute('aria-label',el('go').textContent);
    el('examples').textContent='';
    (english()?['Turn on the light','Close curtains in bedroom','Set light to 40 percent']:data.dictionary.examples)
      .forEach(function(s){card(el('examples'),s,function(){input.value=s;input.oninput();input.focus();});});
  }
  function speechError(code){
    trace(code);
    var reasons={
      'not-allowed':['Нет доступа к микрофону. Проверьте разрешения сайта и браузера.','Microphone denied. Check site and browser permissions.'],
      'service-not-allowed':['Нет доступа к службе распознавания речи.','Speech recognition service is blocked.'],
      'audio-capture':['Микрофон не найден или занят.','Microphone unavailable or in use.'],
      'network':['Служба распознавания недоступна по сети.','Speech service network error.'],
      'language-not-supported':['Язык не поддерживается. Выберите другой язык.','Choose a supported language.'],
      'aborted':['Запись прервана. Попробуйте диктовку с клавиатуры.','Recording interrupted. Try keyboard dictation.'],
      'no-speech':['Речь не обнаружена.','No speech detected.']
    };
    var pair=Object.prototype.hasOwnProperty.call(reasons,code)?reasons[code]:['Не удалось распознать речь.','Speech recognition failed.'];
    notice.textContent=english()?pair[1]+' Type a command.':pair[0]+' Введите текст.';
  }
  function stop(){
    if(!active||listen.disabled)return;
    trace('stop');clearHint();listen.disabled=true;
    var session=active;
    if(session.local){session.stop();return;}
    clearTimeout(timer);
    timer=setTimeout(function(){if(session===active){trace('timeout');resetSpeech();notice.textContent='Нет результата. Повторите или введите текст.';}},3000);
    notice.textContent='Завершаю распознавание…';
    try{session.stop();}catch(ignore){resetSpeech();notice.textContent='Введите команду текстом.';}
  }
  listen.onclick=function(){
    if(cue&&cue.busy()){resetSpeech();notice.textContent='';return;}
    if(active){stop();return;}
    if(!data || listen.hidden)return;
    input.oninput();
    started=Date.now();
    attempts.unshift(new Date(started).toLocaleTimeString()+' '+language()+' '+(offline()?'vosk-'+local.mode.value:el('voice-cue').value));
    attempts.length=Math.min(4,attempts.length);
    trace('tap');
    if(offline()){
      input.value='';
      listen.setAttribute('aria-pressed','true');listen.setAttribute('aria-label','Остановить запись');
      el('go').disabled=true;
      var job=active=local.record(data,function(stage){
        notice.textContent=stage;trace(stage);
      },function(reason,text,send){
        if(active!==job)return;
        resetSpeech(true);trace(reason);notice.textContent=reason;
        if(!text)return;
        input.value=text;tell('voice-active');
        load(true,!send);
      });
      job.local=true;
      return;
    }
    if(cue&&cue.enabled()){
      trace('preparing');
      notice.textContent=english()?'Preparing…':'Подготовка…';
      listen.setAttribute('aria-pressed','true');
      listen.setAttribute('aria-label',english()?'Cancel':'Отменить');
      el('go').disabled=true;
      cue.play(language(),startListening,function(){
        resetSpeech();
        notice.textContent=english()?'Audio did not close. Try again.':'Не удалось освободить звук. Повторите запуск.';
      },trace);
      return;
    }
    startListening();
  };
  function startListening(){
    var session,draft='',finalText='',settled=false,audioStarted=false,interim=false;
    // Keep playback and the next recognition out of the current audio session.
    function awaitEnd(){
      clearHint();
      settled=true;listen.disabled=true;
      clearTimeout(timer);
      timer=setTimeout(function(){
        if(active!==session)return;
        resetSpeech();
        trace('end-timeout');
        if(finalText){
          input.value=finalText;
          notice.textContent=english()?'Check text before submitting.':'Проверьте текст перед отправкой.';
        }
      },3000);
    }
    try{
      session=active=new Speech();
      session.lang=language();session.continuous=false;session.interimResults=true;
      if(cue&&cue.ios){
        noWords=setTimeout(function(){
          if(active!==session||listen.disabled)return;
          trace(audioStarted?'waiting-for-speech':'no-audiostart');
          notice.textContent=audioStarted?
            (english()?'No speech detected yet.':'Браузер пока не обнаружил речь.'):
            (english()?'Waiting for microphone.':'Браузер ещё не начал запись.');
          dictate.textContent=english()?'Open keyboard':'Открыть клавиатуру';
          dictate.hidden=false;
        },4000);
      }
      session.onstart=function(){if(active===session&&!listen.disabled)trace('start');};
      session.onaudiostart=function(){
        if(active===session&&!listen.disabled){
          audioStarted=true;trace('audio');clearTimeout(timer);timer=setTimeout(stop,15000);
          notice.textContent=english()?'Listening…':'Слушаю…';
        }
      };
      session.onaudioend=function(){if(active===session)trace('audio-end');};
      session.onsoundstart=function(){if(active===session)trace('sound');};
      session.onspeechstart=function(){
        if(active===session&&!listen.disabled){
          clearHint();trace('speech');notice.textContent=english()?'Speech detected…':'Слышу речь…';
        }
      };
      session.onnomatch=function(){if(active===session&&!settled){awaitEnd();speechError('no-speech');}};
      session.onresult=function(e){
        if(active!==session||settled)return;
        var result=e.results[e.resultIndex||0];
        if(!result||!result[0])return;
        var phrase=result[0].transcript.trim();
        if(phrase)clearHint();
        if(result.isFinal===false){
          if(phrase&&!interim){interim=true;trace('interim');}
          draft=phrase.length<=200?phrase:'';
          notice.textContent=draft;
          return;
        }
        awaitEnd();
        if(!phrase||phrase.length>200){notice.textContent='Скажите одну короткую команду.';return;}
        trace('result');finalText=phrase;
        notice.textContent=phrase;
      };
      session.onerror=function(e){
        if(active!==session)return;
        if(settled){
          if(finalText){
            input.value=finalText;finalText='';
            trace(e.error);
            notice.textContent=english()?'Check text before submitting.':'Проверьте текст перед отправкой.';
          }
          return;
        }
        awaitEnd();
        speechError(e.error);
        if(draft){
          input.value=draft;
          notice.textContent=english()?'Check draft before submitting.':'Черновик. Проверьте текст перед отправкой.';
        }
      };
      session.onend=function(){
        if(active!==session)return;
        resetSpeech(true);
        if(finalText){
          trace('end');input.value=finalText;
          tell('voice-active');load(true);
        }else if(!settled){
          trace('end-without-result');
          if(draft)input.value=draft;
          notice.textContent=draft?'Черновик. Проверьте текст перед отправкой.':'Не расслышал. Повторите или введите текст.';
        }
      };
      listen.setAttribute('aria-pressed','true');listen.setAttribute('aria-label','Остановить запись');
      notice.textContent=english()?'Opening microphone…':'Включаю микрофон…';
      el('go').disabled=true;
      trace('request');timer=setTimeout(stop,30000);
      session.start();
    }catch(e){resetSpeech(true);speechError(e.name==='NotAllowedError'?'not-allowed':e.name||'start-error');}
  }
  el('voice-cue').addEventListener('change',function(){if(cue&&cue.busy()){resetSpeech();notice.textContent='';}});
  sound.onchange=silence;
  locale.onchange=function(){input.oninput();if(data)configure();};
  function dismiss(){resetSpeech();if(cue)cue.dispose();silence();serial++;archive();past.textContent='';}
  document.addEventListener('keydown',function(e){if(e.key==='Escape'){dismiss();tell('voice-close');}});
  window.addEventListener('pagehide',dismiss);
  document.addEventListener('visibilitychange',function(){
    if(document.hidden)dismiss();else load(false);
  });
  function immediate(count){
    var key='wb-voice-'+(count===1?'single':'group')+':'+name;
    try{
      var value=localStorage.getItem(key);
      if(value)return value==='now';
    }catch(ignore){}
    return count===1;
  }
  function controls(items,forceConfirm){
    if(data.mode!=='control'||!items.length)return;
    var panel=!!data.panel_access, manual=!panel&&!data.trusted;
    if(!window.fetch||(!panel&&!window.isSecureContext)){
      card(out,'Для отправки в этом режиме откройте панель через HTTPS.');return;
    }
    var key=document.createElement('input'), note=document.createElement('p');
    var ticket=serial, button=document.createElement('button'), sending=false;
    if(manual){
      key.type='password';key.autocomplete='off';key.placeholder='Ключ управления Voice';
      out.appendChild(key);
      note.textContent='Выбран режим с ключом. Для обычного доступа выберите «Как на панели» в Расширениях.';
    }
    out.appendChild(note);
    button.textContent=english()?'Send':'Отправить';
    button.hidden=!manual;out.appendChild(button);
    if(!client)client=nonce();
    var body={revision:data.revision,actions:items.map(function(item){
      return {uid:item.id,name:item.turnOn?'turn_on_at':item.action,args:item.args,expected:item.expected};
    })};
    if(screen)body.screen=screen;
    var single=items.length===1&&data.elements.filter(function(d){return d.id===items[0].id;})[0];
    var quick=data.trusted&&data.quick&&single&&single.type==='switch'&&items[0].action==='set_power';
    var direct=!items.some(function(it){return it.action==='close_valve';})&&!forceConfirm&&(panel||quick)&&immediate(items.length);
    function post(path,payload){
      var headers={'X-WB-Editor':'1','X-Voice-Client':client,'Content-Type':'application/json'};
      if(data.trusted)headers['X-Voice-Browser']='1';
      if(manual)headers['X-Voice-Key']=key.value.trim();
      return fetch('../api/voice/panels/'+name+'/'+path,{
        method:'POST',redirect:'error',cache:'no-store',headers:headers,body:JSON.stringify(payload)
      }).then(function(r){
        if(!r.ok)throw Error(String(r.status));
        return r.json();
      });
    }
    function failed(err){
      if(ticket!==serial)return;
      serial++;input.readOnly=false;listen.disabled=false;key.value='';button.hidden=true;el('go').disabled=false;
      note.textContent=err.message==='403'?(manual?'Проверьте ключ Voice и права устройства.':'Нет разрешения. Проверьте режим и выбранные устройства.'):
        err.message==='409'?'План устарел. Введите команду заново.':
        err.message==='503'?'Нет связи с MQTT. Проверьте контроллер.':
        err.message==='429'?'Слишком много запросов. Повторите позже.':
        err.message==='400'?'Проверьте действие, диапазон и шаг значения.':
        sending?'Результат неизвестен. Проверьте устройство. Автоповтора нет.':'Проверка не удалась. Команда не отправлена.';
      say(note.textContent);
    }
    function prepare(){
      if(ticket!==serial||button.disabled)return;
      if(manual&&!/^[!-~]{32,256}$/.test(key.value.trim())){
        note.textContent='Вставьте ключ Voice без кавычек и пробелов.';key.focus();return;
      }
      button.disabled=true;key.disabled=true;el('go').disabled=true;
      note.textContent='Проверяю команду…';
      var timer=setTimeout(function(){failed(Error('timeout'));},15000);
      post('plan',body).then(function(plan){
        clearTimeout(timer);
        if(ticket!==serial)return;
        function send(){
          if(ticket!==serial||sending||document.hidden)return;
          sending=true;clearTimeout(timer);button.hidden=true;
          input.readOnly=true;listen.disabled=true;
          if(key.parentNode)key.parentNode.removeChild(key);
          note.textContent='Отправка…';
          timer=setTimeout(function(){failed(Error('timeout'));},15000);
          post('execute',{plan_id:plan.plan_id,request_id:nonce()}).then(function(result){
            clearTimeout(timer);key.value='';
            if(ticket!==serial)return;
            input.readOnly=false;listen.disabled=false;el('go').disabled=false;
            note.textContent=result.status==='sent'?
              (english()?'Sent. State unconfirmed':'Команда отправлена. Состояние ещё не подтверждено.'):
              (english()?'Check devices. No automatic retry.':'Не все команды отправлены. Проверьте устройства. Автоповтора нет.');
            say(note.textContent);
          }).catch(function(err){clearTimeout(timer);failed(err);});
        }
        if(direct){send();return;}
        note.textContent='';
        button.textContent=(english()?'Execute':'Выполнить')+(items.length>1?' · '+items.length:'');
        button.onclick=send;button.disabled=false;button.hidden=false;
        timer=setTimeout(function(){failed(Error('409'));},plan.seconds*1000);
        button.scrollIntoView({block:'nearest'});
      }).catch(function(err){clearTimeout(timer);failed(err);});
    }
    if(manual)button.onclick=prepare;
    else prepare();
  }
  function check(review) {
    var r = parseVoice(mine.textContent, data, locale.value), choose = r.status === 'ambiguous';
    out.textContent = english()?(choose?'Which device?':r.reason?'No match. Check the command and room.':'Check command'):
      r.reason || (choose ? 'Уточните устройство' : data.mode==='control'?'Выбрано · '+r.items.length:'Результат проверки · '+r.items.length);
    if(r.status==='ready'&&data.mode==='control'&&r.items.length===1)
      out.textContent=english()?'Device':'Устройство';
    if(r.house)out.textContent+=' · Только доступные устройства этой панели';
    var choices=out, labels=Object.create(null);
    function label(item){return [item.room,item.title].filter(Boolean).join(' · ');}
    if(choose){
      choices=document.createElement('div');choices.className='choices';out.appendChild(choices);
      r.items.forEach(function(item){var text=label(item);labels[text]=(labels[text]||0)+1;});
    }
    r.items.forEach(function(item) {
      var text=choose&&!debug?label(item):display(item);
      if(choose&&(debug||labels[text]>1))text+=' · '+item.id;
      card(choices, text, choose ? function(){
        out.textContent = english()?'Selected device':'Выбрано устройство';
        card(out, display(item));
        controls([item],review);
      } : null);
    });
    if(review&&r.reason){
      card(out,english()?'Edit phrase':'Исправить фразу',function(){
        input.value=mine.textContent;input.oninput();input.focus();
      });
    }
    if(r.status==='ready'){controls(r.items,r.house||review);if(data.mode==='control')return;}
    say(english()?(choose?'Which device?':r.items.length?'Check the command':'Please rephrase'):
      choose?'Уточните устройство':r.reason||'Проверьте команду. Устройств '+r.items.length);
  }
  function load(test,review) {
    var request = new XMLHttpRequest(), ticket = ++serial, previous=data&&data.panel_access;
    if(test){
      archive();mine.textContent=input.value.trim();input.value='';
    }
    el('go').disabled=true;
    listen.hidden=true;
    out.textContent = 'Проверяю каталог…';latest();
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
      if(data.panel_access)el('explain').textContent=english()?'Panel access · confirmation in panel settings':'Как на панели · подтверждение настраивается в шестерёнке';
      if(data.trusted)el('explain').textContent=english()?'Authorized screen':'Экран авторизован';
      if(data.context)el('explain').textContent+=' · '+(scope||(english()?'Specify a room':'Укажите комнату'));
      out.textContent = data.elements.length ? '' : 'Нет доступных устройств. Проверьте ID, названия и каналы управления.';
      if(test&&data.panel_access&&!previous){input.value=mine.textContent;out.textContent='Режим изменился. Проверьте текст и нажмите «Отправить».';return;}
      if(test&&data.elements.length){
        check(review);latest();
      }else if(!test&&data.elements.length&&!debug){
        out.textContent=data.mode==='preview'?'Проверка без отправки команд':english()?'What should I do?':'Что сделать?';
      }
      if(!test)begin();
    };
    request.send();
  }
  input.oninput = function(){resetSpeech();silence();serial++;if(data && listen.hidden && data.recognition==='browser' && Speech && window.isSecureContext)configure();archive();el('go').disabled=false;};
  if(window.MutationObserver)new MutationObserver(latest).observe(out,{childList:true,subtree:true});
  el('test').onsubmit = function(e){e.preventDefault();if(!active&&!el('go').disabled){silence();input.blur();load(true);}};
  window.onpageshow = function(e){if(e.persisted) load(false);};
  load(false);
}());
