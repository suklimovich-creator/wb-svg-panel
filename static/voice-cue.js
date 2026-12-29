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
  function cancel(){
    var job=pending;
    if(!job)return;
    pending=null;clearTimeout(job.timer);
    try{
      if(job.ctx)job.ctx.close().catch(function(){});
      if(job.utterance)window.speechSynthesis.cancel();
    }catch(ignore){}
  }
  function play(lang,done,failed){
    var job=pending={};
    function finish(){
      if(pending!==job)return;
      cancel();
      if(document.hidden)failed();
      else done();
    }
    job.timer=setTimeout(finish,600);
    try{
      if(option.value==='tone'){
        var ctx=job.ctx=new Audio();
        var osc=ctx.createOscillator(),gain=ctx.createGain(),t=ctx.currentTime;
        osc.frequency.value=880;
        gain.gain.setValueAtTime(0,t);
        gain.gain.linearRampToValueAtTime(0.10,t+0.006);
        gain.gain.exponentialRampToValueAtTime(0.0001,t+0.078);
        osc.connect(gain);gain.connect(ctx.destination);
        osc.onended=finish;
        osc.start(t);osc.stop(t+0.080);
        if(ctx.state==='suspended')ctx.resume().catch(finish);
      }else{
        var cue=job.utterance=new SpeechSynthesisUtterance(lang==='en-US'?'a':'а');
        cue.lang=lang;cue.volume=0;cue.rate=3;
        cue.onend=cue.onerror=function(){job.utterance=null;finish();};
        window.speechSynthesis.speak(cue);
      }
    }catch(ignore){finish();}
  }
  return {ios:ios,enabled:function(){return ios&&option.value!=='off';},
    busy:function(){return !!pending;},play:play,cancel:cancel};
}());
