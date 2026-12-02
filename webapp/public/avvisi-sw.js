// Service worker solo per le notifiche degli avvisi (niente cache): cliccando una notifica si torna alla web app.
async function tornaAllApp() {
  const finestre = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const finestra of finestre) {
    if ("focus" in finestra) {
      return finestra.focus();
    }
  }
  return self.clients.openWindow("./#/demo/today");
}

function quandoSiCliccaUnaNotifica(evento) {
  evento.notification.close();
  evento.waitUntil(tornaAllApp());
}

self.addEventListener("notificationclick", quandoSiCliccaUnaNotifica);
