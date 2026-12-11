/* 自毁 Service Worker：清理旧离线缓存并注销自身，避免旧页面被缓存后一直显示旧主题。 */
self.addEventListener('install', function(){ self.skipWaiting(); });
self.addEventListener('activate', function(e){
  e.waitUntil((async function(){
    try{ var ks=await caches.keys(); await Promise.all(ks.map(function(k){return caches.delete(k);})); }catch(err){}
    try{ await self.registration.unregister(); }catch(err){}
    try{ await self.clients.claim(); }catch(err){}
  })());
});
