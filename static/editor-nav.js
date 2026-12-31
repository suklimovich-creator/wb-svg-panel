(function(){
    'use strict';
    var menu=document.getElementById('yaml-menu'), trigger=menu.querySelector('summary');
    document.addEventListener('click',function(e){
        if(menu.open&&!trigger.contains(e.target))menu.open=false;
    });
    document.addEventListener('focusin',function(e){
        if(menu.open&&!menu.contains(e.target))menu.open=false;
    });
    document.addEventListener('keydown',function(e){
        if(menu.open&&e.key==='Escape'){
            e.preventDefault();menu.open=false;trigger.focus();
        }
    });
}());
