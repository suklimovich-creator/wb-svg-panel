/* Shared by the panel editor and the element library. */
window.WBEditorYaml = function (host) {
        'use strict';
        var byId = host.byId, empty = host.empty, option = host.option, status = host.status;
        var sheet = byId('yaml-sheet'), input = byId('yaml-text'), files = byId('yaml-file');
        var paint = byId('yaml-paint'), gutter = byId('yaml-lines'), note = byId('yaml-note');
        var diff = byId('yaml-diff'), original = '', filename, version, bad, loading = false;
        var assist=window.WBEditorAssist(host,{
            dirty:host.admin?function(){return false;}:dirty,resize:resize,change:change,say:say,
            open:function(name,hit){if(host.admin)return host.hit(hit);send(name,null,null,null,hit);},
            search:function(payload,done){if(host.admin)return host.search(payload,done);if(!dirty())send(filename,null,payload,done);}
        });
        function dirty() { return !sheet.hidden && input.value !== original; }
        function discard() { return !dirty() || window.confirm('Отбросить изменения текста вне черновика?'); }
        function say(message, error) {
            note.className = error ? 'error' : '';
            note.textContent = message;
        }
        function pos() {
            var a = input.value.slice(0,input.selectionStart).split('\n');
            byId('yaml-pos').textContent = a.length + ':' + (a[a.length-1].length + 1);
        }
        function scroll() {
            paint.scrollTop = gutter.scrollTop = input.scrollTop;
            paint.scrollLeft = input.scrollLeft;
        }
        function escape(s) {
            return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
        }
        function draw() {
            var nums = [], html = input.value.split('\n').map(function(line,i) {
                var error = i+1 === bad;
                nums.push(error ? '<span class="bad">'+(i+1)+'</span>' : i+1);
                var colored = escape(line).replace(/(#[^\n]*|"[^"]*"|'[^']*'|[\wа-яё-]+(?=:\s|:$)|!include|!secret|\b(?:true|false|null|\d+(?:\.\d+)?)\b)/gi,
                    function(word, token, offset, full) {
                        var style = word.charAt(0)==='#' ? 'comment' : full.charAt(offset+word.length)===':' ? 'key' : 'literal';
                        return '<span class="'+style+'">'+word+'</span>';
                    });
                return error ? '<span class="bad">'+(colored || ' ')+'</span>' : colored;
            });
            paint.innerHTML = html.join('\n') + '\u200b';
            gutter.innerHTML = nums.join('\n');
            paint.style.width = input.clientWidth+'px';
            paint.style.height = input.clientHeight+'px';
            gutter.style.height = input.clientHeight+'px';
            scroll();pos();
            byId('yaml-reset').disabled = byId('yaml-compare').disabled = !dirty();
        }
        function change() {
            assist.hide();bad = null;diff.hidden = true;draw();
            if(host.admin){host.changed();return;}
            say(dirty() ? 'Изменения только в этом окне. Проверка сохранит их в черновик.' :
                'Метки __WB_… защищены. Не меняйте якоря, ссылки и !secret.');
        }
        function close() {
            sheet.hidden = true;assist.reset(null);
            document.body.classList.remove('yaml-open');
            input.value = original = paint.textContent = diff.textContent = '';
            (host.admin ? byId('yaml-open') : document.querySelector('#yaml-menu summary')).focus();
        }
        function showFile(r,hit){
            filename = r.file;
            empty('yaml-file');
            r.files.forEach(function(f){option(files,f,f);});
            files.value = filename;
            input.value = r.text;original = host.admin?r.original:input.value;
            sheet.hidden = false;document.body.classList.add('yaml-open');
            input.scrollTop = input.scrollLeft = 0;
            input.setSelectionRange(0,0);assist.reset(r);change();resize();files.focus();
            if(hit){
                var start=input.value.split('\n').slice(0,hit.line-1).join('\n').length+(hit.line>1?1:0);
                var col=input.value.slice(start).split('\n')[0].indexOf(hit.before,hit.column-1);
                start+=Math.max(0,col);input.focus();input.setSelectionRange(start,start+hit.before.length);
                input.scrollTop=Math.max(0,(hit.line-3)*24);scroll();
            }
        }
        function send(name, text, search, done, hit) {
            if (loading || host.busy() || !host.model()) return;
            loading = true; host.lock(true);
            files.disabled = input.readOnly = true;
            say('Проверка…');
            var data = {draft_version:version,file:name,text:text};
            if(search){data=search;data.draft_version=version;}
            host.request('POST',host.draftPath(search?'/yaml/search':'/yaml'),data,function(error,r){
                loading = false; host.lock(false);
                files.disabled = input.readOnly = false;
                if (error) {
                    files.value = filename;
                    if (sheet.hidden) {
                        status((error.line ? 'YAML · строка '+error.line+'. ' : '')+error.message,true);
                        return;
                    }
                    bad = search ? null : error.line;
                    say((bad ? 'Строка '+bad+(error.column ? ', столбец '+error.column : '')+'. ' : '')+
                        error.message+(error.code==='draft_version' ? ' Скопируйте правки и перезагрузите страницу.' : ''),true);
                    draw();
                    if (bad) {
                        var lines = input.value.split('\n'), at = lines.slice(0,bad-1).join('\n').length+(bad>1?1:0);
                        input.focus();input.setSelectionRange(at,at+(lines[bad-1] || '').length);
                        input.scrollTop = Math.max(0,(bad-3)*24);scroll();
                    }
                    return;
                }
                if(search&&!search.apply){done(r);return;}
                if (text !== null || search) {
                    close();empty('details').hidden = true;host.accept(r);
                    var warnings = (r.yaml_warnings || []).join(' ');
                    status(r.undo_limited ? 'Сохранено в черновик. Лимит истории исчерпан.' :
                        'YAML проверен. '+warnings+' Для публикации нажмите «Проверить».');
                    return;
                }
                showFile(r,hit);
            });
        }
        if(!host.admin)byId('yaml-open').onclick = function(){
            if (!host.model() || host.busy() || loading || !host.leaveEdits()) return;
            version = host.model().draft_version;send(null,null);
        };
        files.onchange = function(){
            var next = files.value;files.value = filename;
            if (discard()) send(next,null);
        };
        byId('yaml-close').onclick = function(){if(!loading && discard()) close();};
        byId('yaml-apply').onclick = function(){send(filename,input.value);};
        byId('yaml-reset').onclick = function(){if(!loading && discard()){input.value=original;change();}};
        byId('yaml-compare').onclick = function(){
            if (!diff.hidden) { diff.hidden=true;return; }
            var a=original.split('\n'), b=input.value.split('\n'), i=0, j=0;
            while(i<a.length && i<b.length && a[i]===b[i]) i++;
            while(j<a.length-i && j<b.length-i && a[a.length-1-j]===b[b.length-1-j]) j++;
            diff.textContent = 'Сравнение с черновиком от строки '+(i+1)+'\n'+
                a.slice(i,a.length-j).map(function(s){return '− '+s+'\n';}).join('')+
                b.slice(i,b.length-j).map(function(s){return '+ '+s+'\n';}).join('');
            diff.hidden=false;
        };
        function indent(remove) {
            if(loading) return;
            var a=input.selectionStart,b=input.selectionEnd,start=input.value.lastIndexOf('\n',a-1)+1;
            var block=input.value.slice(start,b);
            var value=remove ? block.replace(/^ {1,2}/gm,'') : block.replace(/^/gm,'  ');
            input.focus();input.setRangeText(value,start,b,'end');
            if(a!==b) input.setSelectionRange(start,start+value.length);
            change();
        }
        byId('yaml-indent').onclick=function(){indent(false);};
        byId('yaml-outdent').onclick=function(){indent(true);};
        input.oninput=function(e){
            change();if(!e.isComposing)assist.suggest(true);
        };
        input.onclick=function(){assist.hide();pos();};
        input.onscroll=scroll;input.onkeyup=pos;
        sheet.onkeydown=function(e){
            e.stopPropagation();
            if(e.key==='Escape'&&assist.visible()){assist.hide();input.focus();return;}
            if((e.ctrlKey||e.metaKey)&&e.key===' '){e.preventDefault();assist.suggest(false);return;}
            if(e.target===input&&/^(Arrow|Home|End|Tab|Enter)/.test(e.key))assist.hide();
            if(e.key==='Escape') byId('yaml-close').click();
            if(e.target!==input || loading) return;
            if(e.key==='Tab'){e.preventDefault();indent(e.shiftKey);}
            if(e.key==='Enter' && !e.isComposing){
                var line=input.value.slice(0,input.selectionStart).split('\n').pop();
                var spaces=line.match(/^ */)[0]+(/:\s*$/.test(line)?'  ':'');
                if(spaces){e.preventDefault();input.setRangeText('\n'+spaces,input.selectionStart,input.selectionEnd,'end');change();}
            }
        };
        window.addEventListener('beforeunload',function(e){if(!host.admin&&dirty()){e.preventDefault();e.returnValue='';}});
        function resize(){
            if(sheet.hidden) return;
            if(window.visualViewport) sheet.style.height=window.visualViewport.height+'px';
            draw();
        }
        window.addEventListener('resize',resize);
        if(window.visualViewport) window.visualViewport.addEventListener('resize',resize);
        return {show:showFile,close:close,change:change,say:say,
            lock:function(v){loading=files.disabled=input.readOnly=v;}};
};
