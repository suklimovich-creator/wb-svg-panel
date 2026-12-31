/* Only a logout notification crosses tabs, never credentials or source. */
(function(){
    'use strict';
    window.addEventListener('storage',function(event){
        if(event.key==='wb-admin-logout'){
            document.body.hidden=true;
            window.location.reload();
        }
    });
    window.addEventListener('pageshow',function(event){
        if(event.persisted)window.location.reload();
    });
}());
