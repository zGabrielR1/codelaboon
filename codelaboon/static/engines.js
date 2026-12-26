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
    const ready = value.engines.filter(engine => engine.installed).length;
    $('#engine-list').replaceChildren(...[...value.engines].sort((a, b) => b.installed - a.installed).map(engine => {
      const card = make('article', '', 'card engine-card');
      const head = make('div', '', 'card-head');
      head.append(make('h3', engine.name || engine.id),
        make('span', engine.installed ? 'Ready' : engine.enabled ? 'Not installed' : 'Disabled',
          'pill' + (engine.installed ? ' ready' : '')));
      card.append(head, make('p', engine.coordination + ' \u00b7 up to ' + engine.worker_limit + (engine.worker_limit === 1 ? ' worker' : ' workers'), 'card-note'));
      if (!engine.installed) {
        const command = make('div', '', 'command');
        const copy = make('button', 'Copy');
        copy.type = 'button';
        copy.onclick = async () => {
          try { await navigator.clipboard.writeText(engine.prepare_command); copy.textContent = 'Copied'; }
          catch { copy.textContent = 'Select it'; }
        };
        command.append(make('code', engine.prepare_command), copy);
        card.append(command);
      }
      return card;
    }));
    $('#engine-list').setAttribute('aria-label', ready + ' of ' + value.engines.length + ' engines ready');
    const now = Date.now() / 1000;
    $('#pool-list').replaceChildren(...value.pool.map(row => {
      const line = make('div', '', 'connection-row');
      const cooling = row.until > now;
      line.append(make('span', row.model, 'connection-name'),
        make('span', cooling ? 'Cooling down: ' + row.reason.replaceAll('_', ' ') + ' until ' + new Date(row.until * 1000).toLocaleTimeString() : 'Available',
          'connection-status' + (cooling ? '' : ' connected')));
      if (row.calls_last_hour !== null) line.append(make('span', row.calls_last_hour + ' calls this hour', 'connection-status'));
      return line;
    }));
    if (!value.pool.length) $('#pool-list').append(make('p', 'No model is resting, and no mission has used one yet.'));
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
