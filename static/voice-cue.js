// WebKit 321436: later sessions can start with no speech events, even after reload.
// Compare a brief tone and muted synthesis. Neither may block the microphone.
window.wbVoiceCue=(function(){
  'use strict';
  var ua=navigator.userAgent;
  var ios=/iPhone|iPad|iPod/.test(ua)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  var version=ua.match(/Version\/(\d+)/)||ua.match(/OS (\d+)_/);
  var option=document.getElementById('voice-cue'),key='wb-voice-prep-v1',pending;
  var Audio=window.AudioContext||window.webkitAudioContext;
  var synth=!!window.speechSynthesis&&!!window.SpeechSynthesisUtterance;
  function refresh(){
    if(!ios)return;
    var affected=!version||Number(version[1])>=27||/OS 18_7/.test(ua);
    option.value=affected?(Audio?'tone':synth?'silent':'off'):'off';
    try{
      var pref=localStorage.getItem(key);
      if(pref==='off'||(pref==='tone'&&Audio)||(pref==='silent'&&synth))option.value=pref;
    }catch(ignore){}
  }
  if(ios&&(Audio||synth)){
    refresh();
    option.parentNode.hidden=false;
    option.querySelector('[value=tone]').disabled=!Audio;
    option.querySelector('[value=silent]').disabled=!synth;
    option.onchange=function(){
      try{localStorage.setItem(key,option.value);}catch(ignore){}
    };
    window.addEventListener('storage',function(e){if(e.key===key)refresh();});
  }
  // One context per window. Suspend playback before handing audio to recognition.
  var context;
  function release(){
    var ctx=context;
    context=null;
    if(ctx&&ctx.state!=='closed')try{return ctx.close();}catch(ignore){}
  }
  function detach(job){
    clearTimeout(job.timer);
    if(job.osc){
      job.osc.onended=null;
      try{job.osc.disconnect();job.gain.disconnect();}catch(ignore){}
    }
    if(job.utterance)try{window.speechSynthesis.cancel();}catch(ignore){}
  }
  function cancel(){
    var job=pending;
    if(!job)return;
    pending=null;detach(job);
    if(job.tone)dispose();
  }
  function dispose(){
    var closing=release();
    if(closing)closing.catch(function(){});
  }
  window.addEventListener('pagehide',function(){cancel();dispose();});
  function play(lang,done,failed,log){
    var job=pending={tone:option.value==='tone'},ctx;
    log=log||function(){};
    function finish(){
      if(pending!==job)return;
      pending=null;detach(job);
      if(document.hidden)failed();
      else done();
    }
    function fault(reason){
      if(pending!==job||job.failed)return;
      job.failed=true;
      log(reason+(ctx?' '+ctx.state:''));
      detach(job);
      var closing=job.tone&&release();
      if(!closing){finish();return;}
      job.timer=setTimeout(function(){
        if(pending!==job)return;
        log('close-timeout');pending=null;failed();
      },400);
      closing.then(finish,function(){
        if(pending!==job)return;
        clearTimeout(job.timer);log('close-error');pending=null;failed();
      });
    }
    function tone(){
      if(pending!==job||job.failed)return;
      try{
        var osc=job.osc=ctx.createOscillator(),gain=job.gain=ctx.createGain(),t=ctx.currentTime;
        osc.frequency.value=880;
        gain.gain.setValueAtTime(0,t);
        gain.gain.linearRampToValueAtTime(0.10,t+0.006);
        gain.gain.exponentialRampToValueAtTime(0.0001,t+0.078);
        osc.connect(gain);gain.connect(ctx.destination);
        osc.onended=function(){
          if(pending!==job||job.failed)return;
          log('tone-end');
          try{
            ctx.suspend().then(function(){
              if(pending!==job||job.failed)return;
              log('output-'+ctx.state);finish();
            },function(){fault('suspend-error');});
          }catch(ignore){fault('suspend-error');}
        };
        osc.start(t);osc.stop(t+0.080);
      }catch(ignore){fault('tone-error');}
    }
    job.timer=setTimeout(function(){fault(job.tone?'tone-timeout':'silent-timeout');},600);
    try{
      if(job.tone){
        if(!context||context.state==='closed')context=new Audio();
        ctx=context;
        log('tone-'+ctx.state);
        if(ctx.state==='running')tone();
        else ctx.resume().then(tone,function(){fault('resume-error');});
      }else{
        var cue=job.utterance=new SpeechSynthesisUtterance(lang==='en-US'?'a':'а');
        cue.lang=lang;cue.volume=0;cue.rate=3;
        cue.onend=cue.onerror=function(e){
          if(pending!==job||job.failed)return;
          job.utterance=null;
          log(e&&e.type==='error'?'silent-error':'silent-end');finish();
        };
        window.speechSynthesis.speak(cue);
      }
    }catch(ignore){fault('prepare-error');}
  }
  return {ios:ios,enabled:function(){return ios&&option.value!=='off';},
    busy:function(){return !!pending;},play:play,cancel:cancel,dispose:dispose};
}());
