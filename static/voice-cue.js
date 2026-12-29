// WebKit 321436: later sessions can start with no speech events, even after reload.
// On affected iOS versions let a short utterance finish before opening the mic.
window.wbVoiceCue=(function(){
  'use strict';
  var ua=navigator.userAgent;
  var ios=/iPhone|iPad|iPod/.test(ua)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  var version=ua.match(/Version\/(\d+)/)||ua.match(/OS (\d+)_/);
  var option=document.getElementById('voice-cue'),key='wb-voice-cue',pending,timer;
  // Some iOS browsers report an older OS version in the user agent.
  var available=ios&&!!window.speechSynthesis&&!!window.SpeechSynthesisUtterance;
  function refresh(){
    if(!available)return;
    option.checked=!version||Number(version[1])>=27||/OS 18_7/.test(ua);
    try{
      var pref=localStorage.getItem(key);
      if(pref!==null)option.checked=pref==='1';
    }catch(ignore){}
  }
  if(available){
    refresh();
    option.parentNode.hidden=false;
    option.onchange=function(){
      try{localStorage.setItem(key,option.checked?'1':'0');}catch(ignore){}
    };
    window.addEventListener('storage',function(e){if(e.key===key)refresh();});
  }
  function cancel(){
    if(!pending)return;
    pending=null;clearTimeout(timer);
    try{window.speechSynthesis.cancel();}catch(ignore){}
  }
  function play(lang,done,failed){
    var cue;
    try{
      cue=new SpeechSynthesisUtterance(lang==='en-US'?'Go ahead':'Говорите');
      cue.lang=lang;
      pending=cue;
      cue.onend=function(){
        if(pending!==cue)return;
        pending=null;clearTimeout(timer);
        if(!document.hidden)done();
        else failed();
      };
      cue.onerror=function(){
        if(pending!==cue)return;
        pending=null;clearTimeout(timer);failed();
      };
      timer=setTimeout(function(){if(pending===cue){cancel();failed();}},5000);
      window.speechSynthesis.speak(cue);
    }catch(ignore){cancel();failed();}
  }
  return {enabled:function(){return available&&option.checked;},
    busy:function(){return !!pending;},play:play,cancel:cancel};
}());
