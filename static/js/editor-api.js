window.WBEditorApi = function(api) {
    'use strict';
    function request(method, path, data, done) {
        var xhr = new XMLHttpRequest();
        xhr.open(method, api + path);
        xhr.timeout = 25000;
        xhr.setRequestHeader('Accept', 'application/json, image/svg+xml');
        if (method === 'POST') {
            xhr.setRequestHeader('Content-Type', 'application/json');
            xhr.setRequestHeader('X-WB-Editor', '1');
        }
        xhr.onload = function () {
            var result = xhr.responseText;
            if ((xhr.getResponseHeader('Content-Type') || '').indexOf('image/svg+xml') < 0) {
                try { result = JSON.parse(result); }
                catch (err) {
                    if (xhr.status >= 200 && xhr.status < 300) {
                        done({message: 'Сервер вернул неожиданный ответ.'});
                        return;
                    }
                    result = {};
                }
            }
            if (xhr.status >= 200 && xhr.status < 300) {
                done(null, result);
            } else {
                done(result.error || {message: xhr.status === 401 || xhr.status === 403 ?
                    'Доступ к редактору отклонён. Проверьте, что вы вошли, и откройте страницу заново.' :
                    'Сервер не смог обработать запрос (HTTP ' + xhr.status + ').'});
            }
        };
        xhr.onerror = function () { done({message: 'Связь с редактором прервалась.'}); };
        xhr.ontimeout = function () { done({message: 'За 25 секунд браузер не получил ответ.'}); };
        xhr.send(data ? JSON.stringify(data) : null);
        return xhr;
    }

    return request;
};
