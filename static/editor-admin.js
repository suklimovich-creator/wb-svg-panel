/* Privileged, tab-local working copy. Never put source, keys or tickets in storage. */
(function(){
    'use strict';
    function el(id){return document.getElementById(id);}
    function empty(id){el(id).textContent='';return el(id);}
    function option(list,value,label){list.add(new Option(label,value));}
    var key=el('admin-key'),area=el('yaml-text'),files=el('yaml-file'),publish=el('admin-publish');
    var edits=Object.create(null),base,name,original,ticket,xhr,timer,deadline,privateFiles;
    var editor=window.WBEditorYaml({admin:true,byId:el,empty:empty,option:option,
        status:status,changed:changed,search:search,hit:hit});
    function status(message,error){
        if(!el('yaml-sheet').hidden){editor.say(message,error);return;}
        el('admin-status').textContent=message;
        el('admin-status').className=error?'error':'';
    }
    function changed(){
        if(area.value===original) delete edits[name];else edits[name]=area.value;
        ticket=null;publish.disabled=true;
        var count=Object.keys(edits).length;
        status((count?'Изменено файлов — '+count+'. ':'')+'Сессия до '+new Date(deadline).toTimeString().slice(0,8)+'.');
    }
    function clear(){
        if(xhr){xhr.onload=xhr.onerror=xhr.ontimeout=null;xhr.abort();xhr=null;}
        editor.lock(false);editor.close();editor.say('');
        empty('yaml-file');empty('yaml-diff');
        edits=Object.create(null);base=name=original=ticket=privateFiles=null;
        key.value='';publish.disabled=true;
    }
    function expire(message){
        clearTimeout(timer);deadline=0;clear();
        if(message&&document.body.getAttribute('data-policy')==='protected'){location.replace('access');return;}
        el('admin-auth').hidden=false;el('admin-actions').hidden=true;
        status(message,true);
    }
    function session(seconds){
        clearTimeout(timer);
        deadline=Date.now()+seconds*1000;
        function tick(){
            var left=deadline-Date.now();
            if(left<=0)expire('Сессия завершена. Войдите заново.');
            else timer=setTimeout(tick,Math.min(left,86400000));
        }
        tick();
        el('admin-actions').hidden=false;el('admin-auth').hidden=true;
    }
    function send(op,done,file){
        if(xhr)return;
        var req=xhr=new XMLHttpRequest(),write=op==='check'||op==='publish';
        req.open('POST','api/editor/admin-yaml',true);
        req.setRequestHeader('Content-Type','application/json');
        req.setRequestHeader('X-WB-Editor','1');
        if(op==='login'){
            req.setRequestHeader('X-MCP-Admin',key.value.trim());key.value='';
        }else req.setRequestHeader('X-WB-Session','1');
        editor.lock(true);status('Подождите…');
        req.timeout=60000;
        req.onload=req.onerror=req.ontimeout=function(){
            if(xhr!==req)return;
            xhr=null;editor.lock(false);files.value=name||'';
            var r={};
            try{r=JSON.parse(req.responseText)||{};}catch(ignore){}
            if(req.status===403){expire(op==='login'?'Проверьте ключ администратора.':(r.error||{}).message);return;}
            if(req.status!==200||!r.seconds){
                status((r.error||{}).message||'Нет ответа. Проверьте подключение и историю перед повторной публикацией.',true);
                if(!deadline)el('admin-auth').hidden=false;
                return;
            }
            if(op!=='logout')session(r.seconds);
            done(r);
        };
        req.send(JSON.stringify({op:op,base:base||null,file:file||null,changes:write?edits:null,
            ticket:op==='publish'?ticket:null,confirm:op==='publish'||!!file&&privateFiles.indexOf(file)>=0}));
    }
    function show(r){
        base=r.base;privateFiles=r.private;name=r.file;
        r.original=original=r.text.replace(/\r\n?/g,'\n');
        r.text=name in edits?edits[name]:original;
        empty('yaml-diff');editor.show(r);
    }
    function login(){
        if(!/^[!-~]{32,}$/.test(key.value.trim())){status('Проверьте ключ администратора.',true);return;}
        send('login',function(){status('Вход выполнен.');});
    }
    el('admin-login').onclick=login;
    key.onkeydown=function(e){if(e.key==='Enter')login();};
    el('admin-logout').onclick=function(){send('logout',function(){
        try{localStorage.setItem('wb-admin-logout',String(Date.now()));}catch(ignore){}
        clear();location.replace('./');
    });};
    el('yaml-open').onclick=function(){send('open',show);};
    files.onchange=function(){
        var next=files.value;files.value=name;
        if(privateFiles.indexOf(next)>=0&&!window.confirm('Показать содержимое '+next+' с паролями?'))return;
        send('read',show,next);
    };
    el('yaml-close').onclick=function(){
        if(xhr||Object.keys(edits).length&&!window.confirm('Отбросить правки во всех файлах?'))return;
        clear();status('Конфигурация закрыта.');
    };
    function notice(r){return r.restart.length?' Перезапустите службу панели для применения '+r.restart.join(', ')+'.':'';}
    el('yaml-apply').onclick=function(){
        if(xhr)return;
        ticket=null;publish.disabled=true;
        if(!Object.keys(edits).length){status('Изменений нет.');return;}
        send('check',function(r){
            ticket=r.ticket;publish.disabled=false;
            status('Проверено · '+r.files.join(', ')+'.'+notice(r));
        });
    };
    publish.onclick=function(){
        if(!xhr&&ticket&&window.confirm('Опубликовать изменения в '+Object.keys(edits).join(', ')+'?')){
            send('publish',function(r){clear();status('Изменения опубликованы.'+notice(r));});
        }
    };
    function search(p,done){
        if(xhr)return;
        var rows=[],q=p.query,r=p.replacement;
        if(p.apply){
            area.value=area.value.split(q).join(r);editor.change();return;
        }
        area.value.split('\n').forEach(function(line,i){
            var parts=line.split(q);
            if(parts.length>1)rows.push({file:name,line:i+1,column:parts[0].length+1,
                count:parts.length-1,before:line,after:parts.join(r),length:q.length});
        });
        done({rows:rows});
    }
    function hit(h){
        var start=area.value.split('\n').slice(0,h.line-1).join('\n').length+(h.line>1?1:0)+h.column-1;
        area.focus();area.setSelectionRange(start,start+h.length);area.scrollTop=Math.max(0,(h.line-3)*24);
    }
    window.addEventListener('beforeunload',function(e){
        if(Object.keys(edits).length){e.preventDefault();e.returnValue='';}
    });
    window.addEventListener('pagehide',function(){expire('');});
    window.addEventListener('pageshow',function(e){if(e.persisted)window.location.reload();});
    document.addEventListener('visibilitychange',function(){
        if(deadline&&Date.now()>=deadline)expire('Сессия завершена.');
    });
    if(location.protocol!=='https:'&&!/^(localhost|127\.0\.0\.1)$/.test(location.hostname)){
        status('Откройте редактор через HTTPS, чтобы войти с ключом.',true);return;
    }
    if(document.body.getAttribute('data-direct')==='1')send('open',show);
    else send('session',function(){status('Сессия администратора активна.');});
}());
