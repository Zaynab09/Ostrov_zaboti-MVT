// Общая подложка для всех карт: схема города и спутник.
const CITY = [38.5598, 68.7870];
const LAYER_NAMES = {
  ru: ['Схема города', 'Спутник'], tg: ['Нақшаи шаҳр', 'Моҳвора'], en: ['Street map', 'Satellite'],
}[document.documentElement.lang] || ['Схема города', 'Спутник'];

function tiles(name, attribution) {
  return L.tileLayer(`https://server.arcgisonline.com/ArcGIS/rest/services/${name}/MapServer/tile/{z}/{y}/{x}`, {maxZoom: 19, attribution});
}

function cityMap(node, center = CITY, zoom = 13) {
  const map = L.map(node, {scrollWheelZoom: false}).setView(center, zoom);
  const street = tiles('World_Street_Map', 'Tiles &copy; Esri &mdash; Source: Esri, OpenStreetMap contributors').addTo(map);
  const photo = tiles('World_Imagery', 'Imagery &copy; Esri, Maxar, Earthstar Geographics, and the GIS User Community');
  L.control.layers({[LAYER_NAMES[0]]: street, [LAYER_NAMES[1]]: photo}, null, {collapsed: false}).addTo(map);
  return map;
}
