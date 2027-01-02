// Affiche les notifications envoyées par notifications/worker.js, et garde la dernière version
// reçue de l'appli pour l'ouvrir sans réseau.
// Le réseau passe toujours en premier : l'appli se met à jour en relisant sa page en ligne (voir
// checkUpdate dans index.html), la copie ne sert que s'il ne répond pas. Elle porte alors
// l'en-tête X-Hors-Ligne, que la page signale.
var COPIE = "matchenda-1";
var ATTENTE = 8000; // réseau trop lent : au-delà, la copie s'il y en a une
var FICHIERS = /\/(index\.html|events\.json|resumes\.json|classements\.json|fiches\.json|combattants\.json|effectifs\.json|compos\.json|regles\.json|notifications\.json|etat\.json|logo[^\/]*\.(svg|png)|manifest\.webmanifest|drapeaux\/[a-z]+\.svg)?$/;

self.addEventListener("install", function(ev){
  // La première visite a lieu avant sw.js : sans cela, l'appli ne s'ouvrirait hors ligne qu'à la deuxième.
  ev.waitUntil(caches.open(COPIE).then(function(copie){
    return Promise.all(["./", "events.json", "resumes.json", "classements.json", "logo.svg"].map(function(f){
      return copie.add(new Request(f, {cache:"no-cache"})).catch(function(){}); // manquera hors ligne, sans bloquer le reste
    }));
  }));
  self.skipWaiting();
});
self.addEventListener("activate", function(ev){ ev.waitUntil(self.clients.claim()); });

function horsLigne(reponse){
  var entetes = new Headers(reponse.headers);
  entetes.set("X-Hors-Ligne", "1");
  return new Response(reponse.body, {status:reponse.status, statusText:reponse.statusText, headers:entetes});
}

self.addEventListener("fetch", function(ev){
  var requete = ev.request, url = new URL(requete.url), base = new URL(self.registration.scope);
  if(requete.method!=="GET") return;
  if(/^fonts\.(googleapis|gstatic)\.com$/.test(url.hostname)){ ev.respondWith(police(requete)); return; }
  if(url.origin!==base.origin || url.pathname.indexOf(base.pathname)!==0 || !FICHIERS.test("/"+url.pathname.slice(base.pathname.length))) return;
  var cle = url.origin+url.pathname.replace(/index\.html$/, "");
  ev.respondWith(caches.open(COPIE).then(function(copie){
    var reseau = fetch(requete).then(function(reponse){
      if(reponse.ok && !reponse.redirected) copie.put(cle, reponse.clone()).catch(function(){}); // redirigée : portail d'un wifi public
      return reponse;
    });
    var secours = function(){ return copie.match(cle).then(function(r){ return r && horsLigne(r); }); };
    var lent = new Promise(function(suite){ setTimeout(suite, ATTENTE); }).then(secours).then(function(r){ return r || reseau; });
    return Promise.race([reseau.catch(function(err){ return secours().then(function(r){ if(!r) throw err; return r; }); }), lent]);
  }));
});

// Les polices ne changent pas : la copie d'abord.
function police(requete){
  return caches.open(COPIE).then(function(copie){
    return copie.match(requete.url).then(function(connue){
      return connue || fetch(requete).then(function(reponse){
        if(reponse.ok || reponse.type==="opaque") copie.put(requete.url, reponse.clone()).catch(function(){});
        return reponse;
      });
    });
  });
}

self.addEventListener("push", function(ev){
  var n = ev.data.json().notification;
  ev.waitUntil(self.registration.showNotification(n.title, {body:n.body, lang:n.lang, tag:n.tag, icon:"logo-512.png", data:n.navigate}));
});

self.addEventListener("notificationclick", function(ev){
  ev.notification.close();
  var url = ev.notification.data;
  ev.waitUntil(self.clients.matchAll({type:"window", includeUncontrolled:true}).then(function(pages){
    if(!pages.length) return self.clients.openWindow(url);
    pages[0].postMessage({open:url}); // l'appli est déjà là : elle ouvre la fiche elle-même
    return pages[0].focus();
  }));
});
