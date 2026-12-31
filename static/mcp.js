(function(){
 'use strict';
 function el(id){return document.getElementById(id);}
 if(el('copy-setup'))el('copy-setup').onclick=function(){
   var b=this;
   function select(){var r=document.createRange(),s=window.getSelection();r.selectNodeContents(el('setup'));s.removeAllRanges();s.addRange(r);}
   if(!navigator.clipboard){select();return;}
   navigator.clipboard.writeText(el('setup').textContent).then(function(){b.textContent='Скопировано';},select);
 };
 el('start-read').onclick=function(){el('mode').value='read';save(false);};
 var lan=!window.isSecureContext&&el('admin').getAttribute('data-lan')==='1';
 if(!window.isSecureContext){
   el('transport').textContent=lan?'HTTP не шифрует ключ и сеанс. Используйте только доверенную сеть.':'Вход по HTTP выключен. См. инструкцию по локальной сети или используйте HTTPS.';
   el('connect').disabled=el('admin').disabled=!lan;
 }
 var items=[],busy=false;
 function option(field,text,value){field.add(new Option(text,value));}
 function request(data,done){
   if(busy||(!window.isSecureContext&&!lan))return;
   if(lan&&el('admin').value&&!confirm('Передать ключ по HTTP без шифрования?'))return;
   busy=true;
   el('shot').removeAttribute('src');el('shot').hidden=true;
   el('result').textContent='Запрос…';
   var xhr=new XMLHttpRequest();
   xhr.open('POST',location.pathname);
   xhr.timeout=15000;
   xhr.setRequestHeader('Content-Type','application/json');
   xhr.setRequestHeader('X-WB-Editor','1');
   if(lan)xhr.setRequestHeader('X-WB-LAN','1');
   if(el('admin').value.trim())xhr.setRequestHeader('X-MCP-Admin',el('admin').value.trim());
   else xhr.setRequestHeader('X-WB-Session','1');
   xhr.onloadend=function(){
     busy=false;
     var r;
     try{r=JSON.parse(xhr.responseText);}catch(e){r={error:'Нет ответа. Проверьте состояние перед повтором.'};}
     el('result').textContent=r.error||JSON.stringify(r.result||r.runtime,null,2);
     if(xhr.status===200&&!r.error){
       if(r.seconds){el('logout').hidden=false;el('admin').value='';setTimeout(function(){location.reload();},Math.min(2147483000,r.seconds*1000+1000));}
       if(r.jpeg){el('shot').src='data:image/jpeg;base64,'+r.jpeg;el('shot').hidden=false;}
       done(r);
     }
   };
   xhr.send(JSON.stringify(data));
 }
 function runtime(r){
   var s=r.runtime;
   el('initial').hidden=true;
   el('controls').hidden=false;
   el('mode').value=s.running?(s.write?'write':'read'):'off';
   el('start-read').hidden=s.running;
   el('test').hidden=!s.running;
   el('issued').textContent=r.issued?'Скопируйте токен сейчас, он показан один раз\n'+r.issued:'';
   items=[];el('device').options.length=0;choose();
   if(s.running)load();
 }
 el('admin').oninput=function(){el('controls').hidden=true;el('issued').textContent=el('result').textContent='';};
 el('logout').onclick=function(){request({op:'logout'},function(){
   try{localStorage.setItem('wb-admin-logout',String(Date.now()));}catch(ignore){}
   if(el('admin').getAttribute('data-shared')==='1')location.replace('../');else location.reload();
 });};
 if(el('admin').getAttribute('data-shared')==='1')request({op:'status'},runtime);
 el('connect').onclick=function(){request({op:'status'},runtime);};
 function save(rotate){
   var mode=el('mode').value;
   if(confirm('Доступ «'+el('mode').selectedOptions[0].text+'». Смена режима или токена отзовёт старый ключ. Применить?'))
     request({op:'save',rotate:rotate,mode:mode},runtime);
 }
 el('save').onclick=function(){save(false);};
 el('rotate').onclick=function(){save(true);};
 function load(){
   request({name:'find_elements'},function(r){
     items=r.result.elements;
     el('device').options.length=0;
     items.forEach(function(e,i){option(el('device'),[e.room,e.title,e.id].filter(Boolean).join(' · '),i);});
     choose();
     el('result').textContent='Элементов в MCP — '+items.length;
   });
 }
 el('load').onclick=load;
 function current(){return items[el('device').selectedIndex];}
 function choose(){
   var e=current(),a=el('action');
   a.options.length=0;
   el('send').hidden=!e;
   if(!e)return;
   option(a,'Прочитать состояние','get_states');
   (e.reads||[]).forEach(function(k){option(a,k,k);});
   Object.keys(e.actions).forEach(function(k){option(a,k,k);});
   fields();
 }
 function fields(){
   var a=current().actions[el('action').value],root=el('args');
   root.textContent='';
   Object.keys(a?a.properties:{}).forEach(function(k){
     var p=a.properties[k],choices=p.type==='boolean'?[true,false]:p.enum;
     var x=document.createElement(choices?'select':'input');
     if(choices)choices.forEach(function(v){option(x,String(v),JSON.stringify(v));});
     else if(p.type==='string'){
       x.type='text';x.required=true;x.maxLength=p.maxLength||64;
       x.placeholder=p.group?'ID из get_list · '+p.group:'Текст пункта';
     }
     else{x.type='number';x.min=p.minimum;x.max=p.maximum;x.step=p.step||'any';x.required=true;}
     x.name=k;
     root.appendChild(document.createTextNode(k+' '+(p.unit||'')+' '));
     root.appendChild(x);
   });
 }
 el('device').onchange=choose;el('action').onchange=fields;
 el('send').onsubmit=function(event){
   event.preventDefault();
   var e=current(),name=el('action').value,write=!!e.actions[name],args=name!=='get_states'?{uid:e.id}:{ids:[e.id]};
   Array.prototype.forEach.call(el('args').children,function(x){args[x.name]=x.type==='number'?Number(x.value):x.type==='text'?x.value:JSON.parse(x.value);});
   if(!write||confirm('Отправить '+name+' '+JSON.stringify(args)+'?'))
     request({name:name,args:args,confirm:write},function(){el('action').selectedIndex=0;fields();});
 };
}());
