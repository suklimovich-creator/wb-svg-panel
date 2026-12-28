(function(){
  'use strict';
  var msg=document.getElementById('message'), id;
  function fail(){msg.textContent='Не удалось прочитать профиль. Проверьте связь и доступ к хранилищу браузера.';}
  try{id=localStorage.getItem('wb-display-id');}catch(e){fail();return;}
  if(!id){msg.textContent='У этого браузера пока нет профиля.';return;}
  fetch('api/display/'+encodeURIComponent(id),{cache:'no-store'}).then(function(r){
    if(r.status===404){msg.textContent='Профиль не найден. Можно выбрать панель или зарегистрироваться.';return;}
    if(!r.ok)throw Error();
    return r.json().then(function(p){
      location.replace('./'+encodeURIComponent(p.panel)+'.html'+(p.query?'?'+p.query:''));
    });
  }).catch(fail);
}());
