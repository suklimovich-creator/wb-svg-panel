(function(){
    'use strict';
    function el(name){return document.getElementById(name);}
    function submit(e){
        e.preventDefault();
        var xhr=new XMLHttpRequest(),input=el('password'),data={op:input?'login':'logout'};
        if(input){data['password']=input.value;input.value='';}
        xhr.open('POST','access');
        xhr.setRequestHeader('Content-Type','application/json');
        xhr.setRequestHeader('X-WB-Editor','1');
        xhr.timeout=15000;
        xhr.onload=xhr.onerror=xhr.ontimeout=function(){
            var result={};
            try{result=JSON.parse(xhr.responseText);}catch(ignore){}
            if(xhr.status===200&&result.ok){
                if(!input)try{localStorage.setItem('wb-admin-logout',String(Date.now()));}catch(ignore){}
                location.replace('./');return;
            }
            el('note').textContent=result.error||'Нет ответа от панели.';
        };
        el('note').textContent='Подождите…';xhr.send(JSON.stringify(data));
    }
    if(!window.isSecureContext){
        if(el('signin'))el('signin').hidden=true;
        el('note').textContent='Для входа нужен HTTPS. Откройте защищённый адрес панели.';
        return;
    }
    if(el('signin'))el('signin').onsubmit=submit;
    if(el('logout'))el('logout').onclick=submit;
}());
