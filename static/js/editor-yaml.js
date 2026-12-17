/* Shared by the panel editor and the element library. */
window.WBEditorYaml = function (host) {
        'use strict';
        var byId = host.byId, empty = host.empty, option = host.option, status = host.status;
        var sheet = byId('yaml-sheet'), input = byId('yaml-text'), files = byId('yaml-file');
        var paint = byId('yaml-paint'), gutter = byId('yaml-lines'), note = byId('yaml-note');
        var diff = byId('yaml-diff'), original = '', filename, version, bad, loading = false;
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
            bad = null;diff.hidden = true;draw();
            say(dirty() ? 'Изменения только в этом окне. Проверка сохранит их в черновик.' :
                'Метки __WB_LOCKED_… защищены. Не меняйте якоря, ссылки и !secret.');
        }
        function close() {
            sheet.hidden = true;
            document.body.classList.remove('yaml-open');
            input.value = original = paint.textContent = diff.textContent = '';
            byId('yaml-open').focus();
        }
        function send(name, text) {
            if (loading || host.busy() || !host.model()) return;
            loading = true; host.lock(true);
            files.disabled = input.readOnly = true;
            say('Проверка…');
            var data = {draft_version:version,file:name,text:text};
            host.request('POST',host.draftPath('/yaml'),data,function(error,r){
                loading = false; host.lock(false);
                files.disabled = input.readOnly = false;
                if (error) {
                    files.value = filename;
                    if (sheet.hidden) { status(error.message,true); return; }
                    bad = error.line;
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
                if (text !== null) {
                    close();empty('details').hidden = true;host.accept(r);
                    var warnings = (r.yaml_warnings || []).join(' ');
                    status(r.undo_limited ? 'Сохранено в черновик. Лимит истории исчерпан.' :
                        'YAML проверен. '+warnings+' Для публикации нажмите «Проверить».');
                    return;
                }
                filename = r.file;
                empty('yaml-file');
                r.files.forEach(function(f){option(files,f,f);});
                files.value = filename;
                input.value = r.text;original = input.value;
                sheet.hidden = false;document.body.classList.add('yaml-open');
                input.scrollTop = input.scrollLeft = 0;
                input.setSelectionRange(0,0);change();resize();files.focus();
            });
        }
        byId('yaml-open').onclick = function(){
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
        input.oninput=change;input.onscroll=scroll;input.onclick=input.onkeyup=pos;
        sheet.onkeydown=function(e){
            e.stopPropagation();
            if(e.key==='Escape') byId('yaml-close').click();
            if(e.target!==input || loading) return;
            if(e.key==='Tab'){e.preventDefault();indent(e.shiftKey);}
            if(e.key==='Enter' && !e.isComposing){
                var line=input.value.slice(0,input.selectionStart).split('\n').pop();
                var spaces=line.match(/^ */)[0]+(/:\s*$/.test(line)?'  ':'');
                if(spaces){e.preventDefault();input.setRangeText('\n'+spaces,input.selectionStart,input.selectionEnd,'end');change();}
            }
        };
        window.addEventListener('beforeunload',function(e){if(dirty()){e.preventDefault();e.returnValue='';}});
        function resize(){
            if(sheet.hidden) return;
            if(window.visualViewport) sheet.style.height=window.visualViewport.height+'px';
            draw();
        }
        window.addEventListener('resize',resize);
        if(window.visualViewport) window.visualViewport.addEventListener('resize',resize);
};
