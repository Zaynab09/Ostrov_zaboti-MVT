// Показывает Push-уведомление и открывает нужную страницу по нажатию.
self.addEventListener('push', event => {
  const data = event.data.json();
  event.waitUntil(self.registration.showNotification(data.title, {body: data.text, data: data.url, icon: '/static/island/persik.webp'}));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(clients.openWindow(event.notification.data || '/notifications/'));
});
