// Кнопка светлой и тёмной темы.
document.getElementById('theme-button').addEventListener('click', () => {
  const page = document.documentElement;
  page.dataset.theme = page.dataset.theme === 'dark' ? 'light' : 'dark';
  localStorage.setItem('theme', page.dataset.theme);
});

// Подсветка текущего раздела в меню и текущей вкладки.
for (const link of document.querySelectorAll('.site-nav a')) {
  if (location.pathname.startsWith(link.pathname)) link.setAttribute('aria-current', 'page');
}
for (const link of document.querySelectorAll('.tabs a')) {
  const here = new URLSearchParams(location.search);
  const section = here.get('category') ? `?category=${here.get('category')}` : here.get('favorites') ? '?favorites=1' : '';
  if (link.pathname === location.pathname && link.search === section) link.setAttribute('aria-current', 'page');
}

// Вопрос перед удалением: <form data-confirm="Удалить?">.
document.addEventListener('submit', event => {
  const question = event.target.dataset.confirm;
  if (question && !window.confirm(question)) event.preventDefault();
});

// Чат открывается на последнем сообщении.
const log = document.querySelector('.chat-log');
if (log) log.scrollTop = log.scrollHeight;
