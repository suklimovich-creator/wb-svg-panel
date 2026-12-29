(function(){
  'use strict';
  function el(id){return document.getElementById(id);}
  var button=el('run'),state=el('state'),words=el('words'),phrase=el('phrase'),level=el('level');
  var lab=el('lab'),model,active,loadTimer,count=0,Audio=window.AudioContext||window.webkitAudioContext;
  var grammar=JSON.stringify(['включи свет','выключи свет','включи свет на кухне','выключи свет на кухне',
    'включи свет в спальне','выключи свет в спальне','включи свет в гостиной','выключи свет в гостиной',
    'открой шторы','закрой шторы','включи подсветку','выключи подсветку','включи вентилятор',
    'выключи вентилятор','включи бра','выключи бра','выключи весь свет','[unk]']);
  words.onchange=function(){el('examples').hidden=words.value!=='home';};
  function ready(message){
    button.textContent='Начать запись';button.disabled=false;
    button.setAttribute('aria-pressed','false');words.disabled=false;
    state.textContent=message;
  }
  function stopTracks(stream){stream.getTracks().forEach(function(t){t.stop();});}
  function release(job){
    clearTimeout(job.timer);
    if(job.node){job.node.port.onmessage=null;job.node.disconnect();job.node.port.close();job.node=null;}
    if(job.source){job.source.disconnect();job.source=null;}
    if(job.stream){stopTracks(job.stream);job.stream=null;}
    if(job.ctx){job.closed=job.ctx.close().catch(function(){return false;});job.ctx=null;}
    level.value=-90;
  }
  function finish(job,text,reason){
    if(job!==active)return;
    active=null;
    var now=performance.now(),item=document.createElement('li'),list=el('rounds');
    release(job);
    if(job.rec)job.rec.remove();
    phrase.textContent=text;
    var timing=job.start?(((job.stop||now)-job.start)/1000).toFixed(1)+' с · '+(job.stop?Math.round(now-job.stop)+' мс':'по паузе'):'';
    item.textContent=(text||reason)+' · '+words.options[words.selectedIndex].text+(timing?' · '+timing:'');
    list.insertBefore(item,list.firstChild);
    if(list.children.length>30)list.removeChild(list.lastChild);
    list.start=++count;el('count').textContent='Попытки · '+count;
    if(!job.closed){ready(reason);return;}
    button.disabled=true;button.setAttribute('aria-pressed','false');
    state.textContent=reason;
    var guard=setTimeout(function(){unavailable('Аудиосистема не освободила микрофон. Обновите стенд.');},2500);
    job.closed.then(function(result){
      clearTimeout(guard);
      if(button.onclick!==listen)return;
      if(result===false)unavailable('Не удалось закрыть запись. Обновите стенд.');
      else ready(reason);
    });
  }
  function stop(job){
    if(job!==active||job.stop)return;
    if(!job.start){finish(job,'','Запуск отменён');return;}
    job.stop=performance.now();release(job);
    button.disabled=true;button.setAttribute('aria-pressed','false');
    state.textContent='Распознаю…';
    job.timer=setTimeout(function(){finish(job,'','Нет ответа от Vosk. Перезагрузите стенд.');},12000);
    try{job.rec.retrieveFinalResult();}catch(e){finish(job,'','Ошибка завершения Vosk');}
  }
  function process(job,data){
    if(job!==active||job.stop)return;
    var sum=0;
    for(var i=0;i<data.length;i++)sum+=data[i]*data[i];
    var db=10*Math.log(sum/data.length+1e-10)/Math.LN10;
    level.value=Math.max(-90,db);
    try{job.rec.acceptWaveformFloat(data,job.ctx.sampleRate);}
    catch(e){finish(job,'','Ошибка передачи звука в Vosk');return;}
    if(db>-45){job.loud++;job.quiet=0;}
    else job.quiet+=data.length/job.ctx.sampleRate;
    if(job.loud>=3&&job.quiet>=1.1)stop(job);
  }
  function start(){
    var job=active={quiet:0,loud:0};
    phrase.textContent='';words.disabled=true;
    button.textContent='Отменить';button.setAttribute('aria-pressed','true');
    state.textContent='Открываю микрофон…';
    job.timer=setTimeout(function(){finish(job,'','Нет ответа от микрофона');},20000);
    function fail(e){
      finish(job,'',e.name==='NotAllowedError'?'Разрешите сайту доступ к микрофону.':'Не удалось начать запись · '+e.name);
    }
    try{
      var ctx=job.ctx=new Audio();
      var capture=navigator.mediaDevices.getUserMedia({audio:{channelCount:1}}).then(function(stream){
        if(job!==active){stopTracks(stream);return;}
        job.stream=stream;
        stream.getAudioTracks()[0].onended=function(){if(job===active&&!job.stop)stop(job);};
      });
      Promise.all([capture,ctx.resume(),ctx.audioWorklet.addModule(lab.dataset.worklet)]).then(function(){
        if(job!==active)return;
        job.rec=new model.KaldiRecognizer(ctx.sampleRate,words.value==='home'?grammar:undefined);
        job.rec.on('partialresult',function(e){
          if(job===active&&!job.stop)phrase.textContent=e.result.partial||'';
        });
        job.rec.on('error',function(){finish(job,'','Ошибка распознавания');});
        job.rec.on('result',function(e){
          if(job!==active)return;
          var text=(e.result.text||'').trim();
          if(!text&&!job.stop)return;
          finish(job,text,!text?'Слова не распознаны':text.indexOf('[unk]')>=0?'Есть неразобранные слова':'Фраза распознана');
        });
        job.source=ctx.createMediaStreamSource(job.stream);
        job.node=new AudioWorkletNode(ctx,'panel-vosk-input');
        job.node.port.onmessage=function(e){process(job,e.data);};
        job.source.connect(job.node);job.node.connect(ctx.destination);
        job.start=performance.now();
        clearTimeout(job.timer);job.timer=setTimeout(function(){stop(job);},10000);
        state.textContent='Слушаю…';button.textContent='Завершить';
      }).catch(fail);
    }catch(e){fail(e);}
  }
  function listen(){if(active)stop(active);else start();}
  button.onclick=listen;
  el('clear').onclick=function(){
    el('rounds').textContent='';el('count').textContent='Попытки · 0';count=0;
    if(!active)phrase.textContent='';
  };
  document.addEventListener('visibilitychange',function(){
    if(document.hidden&&active)finish(active,'','Остановлено при скрытии страницы');
  });
  window.addEventListener('pagehide',function(){
    clearTimeout(loadTimer);
    if(active)finish(active,'','Остановлено');
    if(model)model.terminate();
  });
  window.addEventListener('pageshow',function(e){if(e.persisted)location.reload();});
  function unavailable(reason){
    clearTimeout(loadTimer);state.textContent=reason;
    button.disabled=false;button.textContent='Обновить страницу';
    button.onclick=function(){location.reload();};
  }
  if(!window.isSecureContext||!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia){
    unavailable('Для доступа к микрофону нужен HTTPS.');return;
  }
  if(!Audio||!window.AudioWorkletNode||!window.WebAssembly||!window.Vosk){
    unavailable('Проверьте поддержку WebAssembly, AudioWorklet и загрузку библиотеки Vosk.');return;
  }
  try{
    model=new window.Vosk.Model(new URL(lab.dataset.url,location.href).href,-1);
    loadTimer=setTimeout(function(){model.terminate();unavailable('Модель не загрузилась за три минуты. Проверьте соединение и место на телефоне.');},180000);
    model.on('load',function(e){
      clearTimeout(loadTimer);
      if(!e.result){unavailable('Модель не загрузилась. Проверьте память браузера.');return;}
      ready('Модель готова. Нажмите для записи.');
    });
    model.on('error',function(){
      if(active)finish(active,'','Сбой Vosk');
      unavailable('Ошибка Vosk. Проверьте свободное место и доступность модели.');
    });
  }catch(e){unavailable('Не удалось запустить Vosk · '+e.name);}
}());
