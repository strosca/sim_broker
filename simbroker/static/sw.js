"use strict";
// Nur für Mitteilungen. Seiten und Kurse kommen immer frisch vom Server.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("push", (e) => {
  let m = {};
  try { m = e.data.json(); } catch { /* iOS verlangt trotzdem eine sichtbare Mitteilung */ }
  e.waitUntil(self.registration.showNotification(m.title || "Sim-Broker", { body: m.body || "", tag: m.tag, icon: "/icon-192.png", lang: "de", data: { vid: m.vid, budget: m.budget } }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const { vid, budget } = e.notification.data || {};
  e.waitUntil((async () => {
    const [win] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (!win) return self.clients.openWindow(vid ? `/?budget=${budget}#/bot/${encodeURIComponent(vid)}` : "/");
    if (vid) win.postMessage({ vid, budget });
    return win.focus();
  })());
});
