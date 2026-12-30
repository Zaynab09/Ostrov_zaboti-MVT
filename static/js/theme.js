// Подключается в <head>, чтобы страница сразу открылась в нужной теме.
const savedTheme = localStorage.getItem('theme');
document.documentElement.dataset.theme = savedTheme === 'dark' ? 'dark' : 'light';
