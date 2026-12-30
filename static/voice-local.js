/* One bounded recording, one or two local decodes. No device requests. */
(function(){
  'use strict';
  var settings=document.getElementById('local-settings');
  if(!settings)return;
  var host=window.frameElement?window.parent:window, modelTask;
  var key='voice-local-v1:'+settings.dataset.base;
  function field(id){return document.getElementById('local-'+id);}
  var ids=['mode','pause','limit','threshold','extra','reuse'];
  try{
    var saved=JSON.parse(localStorage.getItem(key)||'{}');
    ids.forEach(function(id){
      var f=field(id),before=f.value;
      if(typeof saved[id]==='string')f.value=saved[id].slice(0,1200);
      if(!f.value)f.value=before;
    });
  }catch(ignore){}
  function save(){
    var prefs={};
    ids.forEach(function(id){prefs[id]=field(id).value;});
    try{localStorage.setItem(key,JSON.stringify(prefs));}catch(ignore){}
  }
  settings.onchange=function(){
    if(host.panelVoiceMic&&(field('reuse').value!=='minute'||field('mode').value==='browser'))host.panelVoiceMic.clear();
    save();
  };
  field('extra').oninput=save;
  function grammar(data){
    var phrases=Object.create(null),count=0;
    function add(s){
      s=String(s||'').toLowerCase().replace(/ё/g,'е').replace(/[^а-я ]/g,' ').replace(/ +/g,' ').trim();
      if(s&&s.length<=100&&!phrases[s]&&count<1500){phrases[s]=true;count++;}
    }
    field('extra').value.split(/[\n,]/).forEach(add);
    data.dictionary.examples.forEach(add);
    add('подсветка за телевизором');
    add('подсветку за телевизором');
    data.elements.forEach(function(e){
      if(e.type==='scene')[e.title].concat(e.aliases||[]).forEach(function(s){add('сцена '+s);});
      (e.scenes||[]).forEach(function(s){add('сцена '+s.title);add('запусти сцену '+s.title);});
    });
    ['ярче','темнее','теплее','холоднее'].forEach(function(word){add('сделай свет '+word);add(word+' на десять процентов');});
    Object.keys(data.dictionary.keys||{}).forEach(function(k){add('телевизор '+data.dictionary.keys[k]);});
    add('закрой кран');add('перекрой кран');add('телевизор переключи звук');
    ['кондиционер','фанкойл'].forEach(function(dev){
      ['нагрев','охлаждение','осушение','авто','вентиляция'].forEach(function(m){add(dev+' режим '+m);});
      ['один','два','три','авто'].forEach(function(v){add(dev+' скорость '+v);});
    });
    add('сцена выключи все');add('сцена выключить все');add('сцена отключи все');
    add('теплый свет');add('нейтральный свет');add('холодный свет');add('полностью холодный свет');
    add('максимально теплый свет');add('белый цвет');add('кельвинов');
    add('во всем доме');
    (data.groups||[]).forEach(function(g){
      [g.name].concat(g.aliases).forEach(function(label){
        add(label);add('включи '+label);add('выключи '+label);
      });
    });
    data.dictionary.rules.forEach(function(r){r[0].split(' ').forEach(add);});
    data.dictionary.numbers.forEach(function(row){row.forEach(add);});
    data.dictionary.forms.forEach(function(row){row.split(' ').forEach(add);});
    add('не нет нельзя без отмени или и потом через');
    add('весь все всю на процентов процента процент градус градусов градуса сто');
    var forms=['свет','подсветку','вентилятор','бра','шторы'];
    Object.keys(data.rooms).forEach(function(k){
      var room=data.rooms[k];
      add(room);add('в '+room);add('на '+room);
      data.dictionary.forms.forEach(function(row){
        var variants=row.split(' ');
        if(variants.indexOf(room.toLowerCase())>=0)variants.forEach(function(v){add('в '+v);add('на '+v);});
      });
    });
    data.elements.forEach(function(e){forms.push(e.title);forms=forms.concat(e.aliases||[]);});
    forms.forEach(add);
    forms.forEach(function(s){add('включи '+s);add('выключи '+s);});
    return JSON.stringify(Object.keys(phrases).concat('[unk]'));
  }
  // Keep the worker in the panel when its Voice iframe is closed.
  function model(){
    var base=new URL(settings.dataset.base,location.href).href;
    if(host.panelVoskTask)return host.panelVoskTask;
    modelTask=new host.Promise(function(resolve,reject){
      var m,done=false,guard=host.setTimeout(fail,180000);
      function fail(){
        if(done)return;
        done=true;host.clearTimeout(guard);
        if(m)m.terminate();
        reject(new Error('Не удалось загрузить Vosk. Проверьте установку в Расширениях.'));
      }
      function start(){
        if(done)return;
        try{
          m=new host.Vosk.Model(base+'ru-022.tar.gz',-1);
          m.on('error',function(){if(done){host.panelVoskTask=null;m.terminate();}else fail();});
          m.on('load',function(e){
            if(done)return;
            if(!e.result){fail();return;}
            done=true;host.clearTimeout(guard);resolve(m);
          });
        }catch(e){fail();}
      }
      if(host.Vosk){start();return;}
      var script=host.document.createElement('script');
      script.src=base+'vosk.js';
      script.integrity='sha256-KVBFFVJul09MsFPPCIEcTeX7KnQAfApalX21DqqNXQw=';
      script.onload=start;script.onerror=fail;
      host.document.head.appendChild(script);
    });
    host.panelVoskTask=modelTask;
    modelTask.catch(function(){host.panelVoskTask=null;});
    return modelTask;
  }
  var listen=document.getElementById('listen');
  function meter(db){
    var gain=Math.min(1,Math.max(0,(db+60)/45));
    listen.style.setProperty('--level',(gain*6).toFixed(1)+'px');
    listen.style.setProperty('--gain',(1+gain*0.23).toFixed(2));
  }
  function record(data,status,finish){
    var mode=field('mode').value,pause=+field('pause').value,limit=+field('limit').value;
    var threshold=+field('threshold').value;
    var ctx,stream,node,source,rec,rate,timer,closed=false,stopped=false,started=false;
    var chunks=[],size=0,loud=0,quiet=0,task;
    function tracks(s){s.getTracks().forEach(function(t){t.stop();});}
    function release(){
      meter(-100);
      clearTimeout(timer);
      if(node){node.port.onmessage=null;node.disconnect();node.port.close();node=null;}
      if(source){source.disconnect();source=null;}
      if(stream){
        stream.getAudioTracks()[0].onended=null;
        if(started&&field('reuse').value==='minute'&&host.panelVoiceMic&&!document.hidden)host.panelVoiceMic.park(stream);
        else tracks(stream);
        stream=null;
      }
      if(ctx){ctx.close().catch(function(){});ctx=null;}
    }
    function dispose(){
      if(rec){var old=rec;rec=null;old.remove();}
    }
    function abort(){closed=true;release();dispose();chunks=[];}
    function end(msg,text,allow){
      if(closed)return;
      abort();finish(msg,text,allow);
    }
    function decode(m,restricted){
      if(closed)return;
      status(restricted?'Vosk · команды…':'Vosk · свободная речь…');
      clearTimeout(timer);
      timer=setTimeout(function(){end('Vosk не ответил. Повторите запись.');},20000);
      try{
        var current=rec=new m.KaldiRecognizer(rate,restricted?grammar(data):undefined);
        current.on('error',function(){if(rec===current)end('Ошибка распознавания Vosk');});
        current.on('result',function(e){
          if(closed||rec!==current)return;
          dispose();
          var text=(e.result.text||'').trim();
          var valid=text&&text.length<=200&&text.indexOf('[unk]')<0;
          var match=valid&&parseVoice(text,data,'ru');
          if(restricted&&mode==='hybrid'&&(!match||(match.status!=='ready'&&!match.suggestion))){
            decode(m,false);return;
          }
          if(!valid){end('Не удалось разобрать фразу. Повторите запись.');return;}
          end(restricted?'Vosk · команды':'Vosk · свободная речь',text,
            match.status==='ready'||match.status==='ambiguous');
        });
        var pcm=new host.Float32Array(size),offset=0;
        chunks.forEach(function(chunk){pcm.set(chunk,offset);offset+=chunk.length;});
        current.acceptWaveformFloat(pcm,rate);
        current.retrieveFinalResult();
      }catch(e){end('Ошибка обработки записи Vosk');}
    }
    function stop(){
      if(stopped||closed)return;
      stopped=true;release();
      if(!started||!size){end('Запись отменена');return;}
      status('Подготовка модели Vosk…');
      task.then(function(m){decode(m,mode!=='free');},function(e){end(e.message);});
    }
    function capture(e){
      if(closed||stopped)return;
      var a=e.data,sum=0;
      chunks.push(a);size+=a.length;
      for(var i=0;i<a.length;i++)sum+=a[i]*a[i];
      var db=10*Math.log(sum/a.length+1e-10)/Math.LN10;
      meter(db);
      if(db>threshold){loud+=a.length;quiet=0;}
      else quiet+=a.length;
      if((loud>rate*0.12&&quiet>=pause*rate)||size>=rate*limit)stop();
    }
    function fail(e){end(e.name==='NotAllowedError'?'Разрешите доступ к микрофону.':'Не удалось запустить запись Vosk.');}
    status('Открываю микрофон…');
    timer=setTimeout(function(){end('Нет ответа от микрофона');},20000);
    try{
      ctx=new (window.AudioContext||window.webkitAudioContext)();rate=ctx.sampleRate;
      var cached=host.panelVoiceMic&&host.panelVoiceMic.take();
      var request=cached?Promise.resolve(cached):host.navigator.mediaDevices.getUserMedia({audio:{channelCount:1}});
      var mic=request.then(function(s){
        if(closed||document.hidden){tracks(s);return;}
        stream=s;
        stream.getAudioTracks()[0].onended=function(){end('Микрофон отключён. Повторите запись.');};
      });
      task=model();
      task.catch(function(e){end(e.message);});
      Promise.all([mic,ctx.resume(),ctx.audioWorklet.addModule(settings.dataset.worklet)]).then(function(){
        if(closed)return;
        source=ctx.createMediaStreamSource(stream);
        node=new AudioWorkletNode(ctx,'panel-vosk-input');
        node.port.onmessage=capture;source.connect(node);node.connect(ctx.destination);
        started=true;clearTimeout(timer);timer=setTimeout(stop,limit*1000);
        status('Слушаю… Нажмите микрофон ещё раз или сделайте паузу.');
      }).catch(fail);
    }catch(e){setTimeout(function(){fail(e);},0);}
    return {stop:stop,abort:abort};
  }
  window.panelVoiceLocal={settings:settings,mode:field('mode'),record:record};
}());
