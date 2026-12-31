/* Shared reference and literal search. Admin searches locally. */
window.WBEditorAssist = function(host, editor) {
    'use strict';
    var el=host.byId, input=el('yaml-text'), box=el('yaml-assist'), help=el('yaml-reference');
    var select=el('yaml-scope'), filter=el('yaml-filter'), search=el('yaml-search');
    var query=el('yaml-query'), replacement=el('yaml-replacement'), range=el('yaml-range');
    var replace=el('yaml-replace'), book={}, context='', active, automatic=false;
    function clear(){
        host.empty('yaml-results');replace.disabled=true;
    }
    function hide(){
        if(box.hidden)return;
        box.hidden=search.hidden=help.hidden=true;
        automatic=false;clear();host.empty('yaml-hints');editor.resize();
    }
    function reset(r){
        hide();active=null;query.value=replacement.value=filter.value='';
        book=r?r.handbook:{};context=r?r.context:'';
        host.empty('yaml-scope');
        var labels={mqtt:'MQTT',root:'Настройки',panel:'Панель',section:'Раздел',tile:'Плитка',voice:'Голос'};
        Object.keys(book||{}).sort().forEach(function(k){
            host.option(select,k,labels[k]||k.slice(5));
        });
    }
    function row(parent, title, detail, click){
        var b=document.createElement('button'), key=document.createElement('strong'), sub=document.createElement('small');
        key.textContent=title;sub.textContent=detail;b.type='button';
        b.appendChild(key);b.appendChild(sub);b.onclick=click;parent.appendChild(b);
    }
    // Estimate scope from siblings within the same indented mapping. No YAML execution.
    function cursor(){
        var pos=input.selectionStart, lines=input.value.split('\n'), before=input.value.slice(0,pos).split('\n');
        var index=before.length-1, line=lines[index], start=pos-before[index].length;
        var prefix=/^( *(?:- +)?)([\w-]*)(?:: *(.*))?$/.exec(before[index]);
        var depth=prefix?prefix[1].length:line.match(/^ */)[0].length;
        var scope=context==='root'?'root':context==='panels'?'panel':'tile', kind, parent='';
        function sibling(i){
            var s=lines[i], pad=s.match(/^ */)[0].length, m=/^ *(?:- +)?type: *['"]?([\w-]+)/.exec(s);
            if(!s.trim()||/^ *#/.test(s))return true;
            if(m&&s.indexOf('type:')===depth)kind=m[1];
            if(pad<depth){if(i<index)parent=s.trim().split(':')[0];return false;}
            return true;
        }
        if(!/^ *- /.test(line)){
            for(var i=index-1;i>=0&&sibling(i);i--){}
        }
        for(var j=index+1;j<lines.length&&!/^ *- /.test(lines[j])&&sibling(j);j++){}
        if(depth&&context==='root')scope='panel';
        if(context==='sections'||parent==='sections')scope='section';
        if(book.mqtt&&(parent==='mqtt'||context==='mqtt'))scope='mqtt';
        if(parent==='voice'||context==='voice')scope='voice';
        if(context==='elements'||context==='tiles'||parent==='tiles'||(scope!=='section'&&/^ *- /.test(line)))scope='tile';
        if(kind&&book['type:'+kind])scope='type:'+kind;
        var value=prefix&&prefix[3]!==undefined;
        return {scope:scope,key:prefix?prefix[2]:'',value:value,line:line,start:start,
            offset:prefix?start+prefix[1].length:pos,partial:value?prefix[3]:prefix?prefix[2]:'',
            valid:prefix&&input.selectionEnd===pos&&pos===start+line.length};
    }
    function hints(){
        var fields=book[select.value]||{}, target=host.empty('yaml-hints'), c=active;
        var term=filter.value.toLowerCase(), spec=fields[c.key];
        function insert(s){
            if(!c.valid||input.readOnly)return;
            input.focus();input.setRangeText(s,c.value?c.start+c.line.length-c.partial.length:c.offset,
                c.start+c.line.length,'end');
            hide();editor.change();
        }
        if(c.valid&&c.value&&Array.isArray(spec)&&spec[1].length){
            spec[1].forEach(function(v){
                if(String(v).indexOf(c.partial)===0&&String(v).indexOf(term)>=0)
                    row(target,String(v),spec[0],function(){insert(String(v));});
            });
        }else{
            Object.keys(fields).sort().forEach(function(key){
                var field=fields[key], desc=field[0]+(field[1].length?' · '+field[1].join(', '):'');
                if((key+' '+desc).toLowerCase().indexOf(term)<0)return;
                if(automatic&&key.indexOf(c.key)!==0)return;
                row(target,key,desc,function(){if(!c.value)insert(key+': ');});
            });
        }
        if(!target.children.length){
            if(automatic){hide();return;}
            target.textContent='Совпадений нет';
        }
        box.scrollTop=0;editor.resize();
    }
    function suggest(auto){
        if(!book||input.readOnly)return;
        active=cursor();
        if(auto&&(!active.valid||(!active.value&&active.key.length<2)||
            (active.value&&!(book[active.scope]&&Array.isArray(book[active.scope][active.key])&&book[active.scope][active.key][1].length)))){
            if(automatic)hide();return;
        }
        automatic=auto;box.hidden=help.hidden=false;search.hidden=true;
        select.value=active.scope;filter.value='';hints();
    }
    filter.oninput=select.onchange=function(){automatic=false;hints();};
    el('yaml-help').onclick=function(){if(help.hidden||automatic)suggest(false);else hide();};
    el('yaml-find').onclick=function(){
        if(!search.hidden){hide();return;}
        if(editor.dirty()){editor.say('Сначала сохраните текст в черновик или сбросьте изменения.',true);return;}
        hide();box.hidden=search.hidden=false;query.focus();editor.resize();
    };
    query.oninput=replacement.oninput=range.onchange=clear;
    function scan(apply){
        var q=query.value,r=replacement.value,scope=range.value;
        if(!q.trim()){editor.say('Введите текст для поиска.',true);return;}
        if(apply&&!window.confirm('Заменить все показанные совпадения в черновике?'))return;
        clear();
        editor.search({query:q,replacement:r,file:scope==='one'?el('yaml-file').value:null,apply:apply},function(data){
            if(search.hidden||q!==query.value||r!==replacement.value||scope!==range.value)return;
            var count=0,target=el('yaml-results');
            data.rows.forEach(function(hit){
                count+=hit.count;
                row(target,hit.file+' · '+hit.line,hit.before+' → '+(hit.after||'∅'),function(){
                    editor.open(hit.file,hit);
                });
            });
            replace.disabled=!count||q===r;
            editor.say('Совпадений: '+count+'. Замена только в черновике.');
            editor.resize();
        });
    }
    el('yaml-scan').onclick=function(){scan(false);};
    replace.onclick=function(){scan(true);};
    return {reset:reset,hide:hide,suggest:suggest,visible:function(){return !box.hidden;}};
};
