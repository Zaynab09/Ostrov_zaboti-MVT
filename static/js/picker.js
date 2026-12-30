// Выбор точки на карте в формах с координатами.
{
  const node = document.getElementById('picker-map');
  const lat = document.querySelector('[name=latitude]');
  const lng = document.querySelector('[name=longitude]');
  const read = () => lat.value && lng.value ? [Number(lat.value), Number(lng.value)] : null;
  const map = cityMap(node, read() || CITY, 13);
  let mark = null;
  const draw = point => {
    mark?.remove();
    if (point && point.every(Number.isFinite)) mark = L.circleMarker(point, {radius: 10, color: '#855232'}).addTo(map);
  };
  draw(read());
  map.on('click', event => {
    lat.value = event.latlng.lat.toFixed(6);
    lng.value = event.latlng.lng.toFixed(6);
    draw(read());
  });
  for (const input of [lat, lng]) input.addEventListener('change', () => draw(read()));
}
