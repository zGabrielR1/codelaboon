'use strict';
const $ = selector => document.querySelector(selector);
let token = '';

async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { 'X-Codelaboon-Token': token, ...options.headers } });
  const value = await response.json();
  if (!response.ok) throw Error(value.error || 'Request failed');
  return value;
}

const make = (tag, text, className) => {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
};

async function refresh() {
  $('#engines-error').hidden = true;
  try {
    const value = await api('/api/engines');
    $('#engine-list').replaceChildren(...value.engines.map(engine => {
      const card = make('article', '', 'card');
      card.append(make('h3', engine.id),
        make('p', engine.installed ? 'Ready' : engine.enabled ? 'Not installed' : 'Disabled',
          'card-status' + (engine.installed ? ' connected' : '')),
        make('p', engine.coordination + ' \u00b7 up to ' + engine.worker_limit + ' workers', 'card-note'));
      if (!engine.installed) card.append(make('code', engine.prepare_command));
      return card;
    }));
    const now = Date.now() / 1000;
    $('#pool-list').replaceChildren(...value.pool.map(row => {
      const line = make('div', '', 'connection-row');
      const cooling = row.until > now;
      line.append(make('span', row.model, 'connection-name'),
        make('span', cooling ? 'Cooling down: ' + row.reason.replaceAll('_', ' ') + ' until ' + new Date(row.until * 1000).toLocaleTimeString() : 'Available',
          'connection-status' + (cooling ? '' : ' connected')),
        make('span', row.calls_last_hour + ' calls this hour', 'connection-status'));
      return line;
    }));
    if (!value.pool.length) $('#pool-list').append(make('p', 'No mission has used a model yet.'));
  } catch (error) {
    $('#engines-error').textContent = error.message;
    $('#engines-error').hidden = false;
  }
}

$('#engines-refresh').onclick = refresh;
$('#run-doctor').onclick = async () => {
  const button = $('#run-doctor'), output = $('#doctor-output');
  button.disabled = true;
  output.hidden = false;
  output.textContent = 'Running\u2026';
  try { output.textContent = (await api('/api/doctor', { method: 'POST' })).output; }
  catch (error) { output.textContent = error.message; }
  button.disabled = false;
};
(async () => {
  try { token = (await api('/api/session')).token; await refresh(); }
  catch (error) { $('#engines-error').textContent = error.message; $('#engines-error').hidden = false; }
})();
