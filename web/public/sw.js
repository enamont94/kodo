self.addEventListener("install", (e) => e.waitUntil(self.skipWaiting()));
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.mode === "navigate")
    e.respondWith(
      fetch(e.request).catch(
        () =>
          new Response(
            '<!doctype html><html lang="fr"><meta charset=utf-8><title>Kodo</title><meta name="viewport" content="width=device-width"><body style="background:#141413;color:#f4f4f1;padding:2rem;font:17px system-ui"><b style="color:#ff6500">Kodo</b><p>Connexion interrompue. Les missions en cours continuent sur le serveur.</p><a style="color:inherit" href="/">Réessayer</a><script>window.ononline=()=>location.reload()</script>',
            { headers: { "Content-Type": "text/html" } },
          ),
      ),
    );
});
const messages = {
  review: "Une mission attend votre validation.",
  answered: "Kodo a répondu.",
  pr_open: "La pull request est ouverte.",
  merged: "La pull request est fusionnée.",
  failed: "Une mission a échoué.",
};
self.addEventListener("push", (e) => {
  const data = e.data.json();
  e.waitUntil(
    self.registration.showNotification("Kodo", {
      body: messages[data.state] || "Le statut de votre mission a changé.",
      icon: "/icon-192.png",
      tag: data.id,
      data: data.id,
    }),
  );
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = "/?job=" + encodeURIComponent(e.notification.data);
  e.waitUntil(
    (async () => {
      const [open] = await self.clients.matchAll({ type: "window" });
      if (!open) return self.clients.openWindow(url);
      await open.focus();
      return open.navigate(url);
    })(),
  );
});
