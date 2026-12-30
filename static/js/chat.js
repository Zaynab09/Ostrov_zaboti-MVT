// Живой чат. Если WebSocket недоступен, форма отправляется обычным способом.
const chat = document.getElementById('chat');
const form = document.getElementById('chat-form');
const note = document.getElementById('chat-note');
const address = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/messages/${chat.dataset.id}/`;
const socket = new WebSocket(address);

function show(message) {
  const item = document.createElement('div');
  item.className = message.author === chat.dataset.me ? 'bubble mine' : 'bubble';
  const head = document.createElement('small');
  head.textContent = `${message.author} · ${message.time}`;
  const text = document.createElement('p');
  text.textContent = message.text;
  item.append(head, text);
  chat.append(item);
  chat.scrollTop = chat.scrollHeight;
}

socket.addEventListener('message', event => {
  const data = JSON.parse(event.data);
  note.textContent = data.error || '';
  if (data.message) {
    show(data.message);
    if (data.message.author === chat.dataset.me) form.reset();
  }
});

form.addEventListener('submit', event => {
  if (socket.readyState !== WebSocket.OPEN) return;
  event.preventDefault();
  socket.send(JSON.stringify({text: form.text.value}));
});

chat.scrollTop = chat.scrollHeight;
