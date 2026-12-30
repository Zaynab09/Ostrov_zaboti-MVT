// Если нашедший согласен, добавляем к сообщению его координаты.
document.querySelector('[name=consent]')?.addEventListener('change', event => {
  const checkbox = event.target;
  if (!checkbox.checked) return;
  const refuse = () => { checkbox.checked = false; };
  if (!navigator.geolocation) return refuse();
  navigator.geolocation.getCurrentPosition(({coords}) => {
    document.querySelector('[name=latitude]').value = coords.latitude.toFixed(6);
    document.querySelector('[name=longitude]').value = coords.longitude.toFixed(6);
  }, refuse, {timeout: 10000});
});
