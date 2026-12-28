// País de las páginas públicas: sale de la URL (/us/..., /ve/...) y de countries.py
// (vía /api/v1/public/countries).
const Muevo = (() => {
  const slug = location.pathname.split('/')[1].toLowerCase();

  async function getJson(url) {
    const res = await fetch(url);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return res.json();
  }

  async function countries() { return getJson('/api/v1/public/countries'); }

  async function country() { return (await countries()).find(c => c.slug === slug) || null; }

  function option(value, text) {
    const o = document.createElement('option');
    o.value = value; o.textContent = text;
    return o;
  }

  // Llena el <select> de estados y, si hay campo de ciudad, sugiere las del estado elegido
  // (se puede escribir otra: el campo sigue siendo libre).
  async function bindLocation(iso2, stateId, cityId) {
    const state = document.getElementById(stateId);
    const states = await getJson('/api/v1/public/states?country=' + encodeURIComponent(iso2));
    state.replaceChildren(option('', 'Elige…'), ...states.map(s => option(s.code, s.name)));

    const city = cityId && document.getElementById(cityId);
    if (!city) return;
    const list = document.createElement('datalist');
    list.id = cityId + '_list';
    city.after(list);
    city.setAttribute('list', list.id);
    city.setAttribute('autocomplete', 'off');
    const load = async () => {
      if (!state.value) { list.replaceChildren(); return; }
      const names = await getJson(`/api/v1/public/cities?country=${encodeURIComponent(iso2)}&state=${encodeURIComponent(state.value)}`);
      list.replaceChildren(...names.map(n => option(n, '')));
    };
    state.addEventListener('change', () => load().catch(() => list.replaceChildren()));
  }

  return { slug, countries, country, bindLocation };
})();
