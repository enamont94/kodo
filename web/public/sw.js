self.addEventListener("install", (e) => e.waitUntil(self.skipWaiting()));
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.mode === "navigate")
    e.respondWith(
      fetch(e.request).catch(
        () =>
          new Response(
            '<html lang="fr"><meta charset=utf-8><meta name="viewport" content="width=device-width"><body style="background:#101010;color:white;padding:2rem;font:18px system-ui"><b style="color:#ff6500">KODO</b><p>Connexion interrompue. Les missions restent sur le serveur.</p><a style="color:white" href="/">Reconnexion</a><script>window.ononline=()=>location.reload()</script>',
            { headers: { "Content-Type": "text/html" } },
          ),
      ),
    );
});
self.addEventListener("push", (e) => {
  const data = e.data.json();
  e.waitUntil(
    self.registration.showNotification("KODO", {
      body:
        data.state === "review"
          ? "Une mission attend votre validation."
          : "Le statut de votre mission a changé.",
      icon: "/kodo.webp",
      tag: data.id,
      data: data.id,
    }),
  );
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(
    self.clients.openWindow("/?job=" + encodeURIComponent(e.notification.data)),
  );
});
