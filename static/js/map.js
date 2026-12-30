const {markers, center, open} = JSON.parse(document.getElementById('map-data').textContent);
const form = document.getElementById('map-form');
const map = cityMap('map', center ? center.slice(0, 2) : CITY, 13);
const element = (tag, text) => Object.assign(document.createElement(tag), {textContent: text});

const pins = markers.map(item => {
  const point = [item.lat, item.lng];
  const icon = element('b', item.symbol);
  icon.style.background = item.color;
  const pin = item.radius
    ? L.circle(point, {radius: item.radius, color: item.color, weight: 2, fillOpacity: .23, dashArray: '5 4'})
    : L.marker(point, {title: item.title, icon: L.divIcon({className: 'island-pin', html: icon, iconSize: [34, 34], iconAnchor: [17, 17]})});
  // textContent: заголовки пишут пользователи, их нельзя вставлять как HTML.
  const card = element('div', '');
  card.className = 'map-popup';
  card.append(element('small', item.label), element('h3', item.title));
  for (const text of [item.address, item.hours, item.phone]) if (text) card.append(element('p', text));
  if (item.url) card.append(Object.assign(element('a', open), {href: item.url}));
  return pin.bindPopup(card).addTo(map);
});
for (const button of document.querySelectorAll('[data-marker]')) {
  button.addEventListener('click', () => {
    const pin = pins[Number(button.dataset.marker)];
    map.setView(pin.getLatLng(), 15);
    pin.openPopup();
  });
}

let mark = null;
function choose(lat, lng) {
  form.latitude.value = lat.toFixed(6);
  form.longitude.value = lng.toFixed(6);
  form.radius_km.value ||= '3';
  mark?.remove();
  mark = L.circleMarker([lat, lng], {radius: 8, color: '#855232'}).addTo(map);
}
map.on('click', event => choose(event.latlng.lat, event.latlng.lng));
if (center) {
  const area = L.circle(center.slice(0, 2), {radius: center[2] * 1000, color: '#986343', fillOpacity: .055, interactive: false}).addTo(map);
  map.fitBounds(area.getBounds());
}
document.getElementById('locate').addEventListener('click', () => navigator.geolocation?.getCurrentPosition(position => {
  choose(position.coords.latitude, position.coords.longitude);
  form.submit();
}));
