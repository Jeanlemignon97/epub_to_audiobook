// Ne jamais mettre en cache une réponse API ou le contenu privé d'un livre.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) =>
  event.waitUntil(self.clients.claim()),
);
self.addEventListener("fetch", (event) => {
  if (
    event.request.mode === "navigate" &&
    new URL(event.request.url).pathname === "/"
  ) {
    event.respondWith(
      fetch(event.request).catch(
        () =>
          new Response(
            "Reconnectez-vous à Internet pour ouvrir votre bibliothèque.",
            { headers: { "Content-Type": "text/plain; charset=utf-8" } },
          ),
      ),
    );
  }
});
