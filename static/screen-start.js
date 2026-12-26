(function(){
  'use strict';
  var key='wb-display-id', button=document.getElementById('register'), msg=document.getElementById('message');
  function fail(){msg.textContent='Не удалось прочитать профиль. Проверьте соединение и доступ браузера к хранилищу.';}
  function start(id){
    if (!id) return;
    button.hidden=true;
    document.getElementById('identity').textContent=id;
    msg.textContent='Загружаем настройки…';
    fetch('api/display/'+encodeURIComponent(id),{cache:'no-store'}).then(function(r){
      if(r.status===404){
        msg.textContent='Браузер '+id.slice(-6)+'. Введите этот ID в редакторе «Экраны», опубликуйте профиль и обновите страницу.';
        return;
      }
      if(!r.ok) throw Error();
      return r.json().then(function(p){
        location.replace('./'+encodeURIComponent(p.panel)+'.html'+(p.query?'?'+p.query:''));
      });
    }).catch(fail);
  }
  button.onclick=function(){
    try{
      var bytes=crypto.getRandomValues(new Uint8Array(16)), id='web-';
      for(var i=0;i<bytes.length;i++) id+=('0'+bytes[i].toString(16)).slice(-2);
      localStorage.setItem(key,id);start(id);
    }catch(e){fail();}
  };
  try{start(localStorage.getItem(key));}catch(e){fail();}
}());
