// Кнопка «Включить в этом браузере» на странице настроек уведомлений.
const pushButton = document.getElementById('push-button');

function keyToBytes(key) {
  const text = atob(key.replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(text, letter => letter.charCodeAt(0));
}

async function subscribe() {
  const status = document.getElementById('push-status');
  try {
    if (await Notification.requestPermission() !== 'granted') throw new Error('denied');
    await navigator.serviceWorker.register('/sw.js');
    const worker = await navigator.serviceWorker.ready;
    const subscription = await worker.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyToBytes(pushButton.dataset.key),
    });
    const answer = await fetch(pushButton.dataset.url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value},
      body: JSON.stringify(subscription),
    });
    if (!answer.ok) throw new Error('server');
    status.textContent = pushButton.dataset.done;
  } catch (error) {
    status.textContent = pushButton.dataset.failed;
  }
}

if (pushButton) {
  if ('serviceWorker' in navigator && 'PushManager' in window) pushButton.addEventListener('click', subscribe);
  else pushButton.disabled = true;
}
