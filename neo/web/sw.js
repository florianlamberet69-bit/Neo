// Le « service worker » de Néo : il rend l'appli installable (téléphone, tablette, PC) et affiche une page
// d'attente quand il n'y a pas de réseau. Il ne garde AUCUNE de tes données en cache : tout vient du serveur.
const CACHE = "neo-v1";
const HORS_LIGNE = ["/hors-ligne.html", "/icone-192.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(HORS_LIGNE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((noms) => Promise.all(noms.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;            // le reste passe directement par le réseau
  e.respondWith(fetch(e.request).catch(() => caches.match("/hors-ligne.html")));
});
