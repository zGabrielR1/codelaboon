// Desktop page: the vision operator with its approvals, and app connection profiles.
'use strict';
(() => {
  const $ = selector => document.querySelector(selector);
  let token = '', current = null, shownStep = '', timer = null;
  const call = async (path, body) => {
    const response = await fetch(path, {
      method: body ? 'POST' : 'GET',
      headers: { 'Content-Type': 'application/json', 'X-Codelaboon-Token': token },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    const value = await response.json();
    if (!response.ok) throw Error(value.error || 'Request failed');
    return value;
  };
  const make = (tag, text, className) => {
    const element = document.createElement(tag);
    element.textContent = text;
    if (className) element.className = className;
    return element;
  };
  const running = run => ['starting', 'thinking', 'waiting', 'acting'].includes(run?.status);

  async function screenshot(run) {
    const response = await fetch('/api/operator/screen?id=' + run.id, { headers: { 'X-Codelaboon-Token': token } });
    if (!response.ok) return;
    const reader = new FileReader();
    reader.onload = () => { $('#operator-screen').src = reader.result; $('#operator-screen').hidden = false; };
    reader.readAsDataURL(await response.blob());
  }

  async function poll() {
    clearTimeout(timer);
    try {
      current = (await call('/api/operator')).runs[0] || null;
      $('#operator-run').hidden = !current;
      if (current) {
        $('#operator-state').textContent = current.status.replace('_', ' ') + (current.message ? ': ' + current.message : '');
        $('#operator-steps').replaceChildren(...current.steps.map(step => make('li', step.replace(/^\d+\.\s*/, ''))));
        $('#operator-stop').hidden = !running(current);
        const pending = current.pending;
        $('#operator-approval').hidden = !pending;
        if (pending) {
          const action = { ...pending.action };
          delete action.why;
          delete action.sensitive;
          $('#operator-pending').textContent = JSON.stringify(action);
          $('#operator-why').textContent = 'The model says: ' + (pending.action.why || 'nothing');
        }
        const step = current.id + ':' + current.steps.length + ':' + (pending?.step || '');
        if (step !== shownStep) { shownStep = step; await screenshot(current); }
      }
    } catch (error) { $('#operator-error').textContent = error.message; }
    if (running(current)) timer = setTimeout(poll, 1500);
  }

  $('#operator-form').onsubmit = async event => {
    event.preventDefault();
    $('#operator-error').textContent = '';
    try {
      await call('/api/operator', {
        goal: $('#operator-goal').value, model: $('#operator-model').value.trim(),
        approval: $('#operator-mode').value, max_steps: Number($('#operator-max').value),
      });
      await poll();
    } catch (error) { $('#operator-error').textContent = error.message; }
  };
  for (const [id, approve] of [['#operator-allow', true], ['#operator-deny', false]]) {
    $(id).onclick = async () => {
      $('#operator-approval').hidden = true;
      try { await call('/api/operator/decide', { id: current.id, step: current.pending.step, approve }); }
      catch (error) { $('#operator-error').textContent = error.message; }
      poll();
    };
  }
  $('#operator-stop').onclick = async () => {
    try { await call('/api/operator/stop', { id: current.id }); }
    catch (error) { $('#operator-error').textContent = error.message; }
    poll();
  };

  function controls(app) {
    const box = make('div', '');
    const model = document.createElement('input');
    model.value = 'free';
    model.setAttribute('aria-label', 'Model for ' + app.label);
    const actions = make('div', '', 'card-actions');
    const note = make('p', app.configured ? 'This app is set to use Codelaboon.' : '', 'card-note');
    for (const [action, text] of [['launch', 'Use Codelaboon models and open'], ['test', 'Test model'], ['restore', 'Restore original settings']]) {
      const button = make('button', text);
      button.type = 'button';
      button.disabled = action === 'restore' && !app.configured;
      button.onclick = async () => {
        note.textContent = 'Working…';
        try {
          note.textContent = (await call('/api/desktop-apps', { app: app.id, action, model: model.value })).message;
          if (action !== 'test') actions.lastChild.disabled = action === 'restore';
        } catch (error) { note.textContent = error.message; }
      };
      actions.append(button);
    }
    box.append(model, actions, note);
    return box;
  }

  async function apps() {
    const { apps } = await call('/api/desktop-apps');
    $('#desktop-apps').replaceChildren(...apps.map(app => {
      const card = make('article', '', 'card');
      card.append(make('h3', app.label),
        make('p', app.path ? 'Installed' : 'Not found on this computer', 'card-status' + (app.path ? ' connected' : '')));
      const details = document.createElement('details');
      details.append(make('summary', app.mode === 'unsupported' ? 'Why it cannot be connected' : 'How to connect'));
      if (app.start) details.append(make('p', 'First run:'), make('pre', app.start));
      for (const step of app.steps) details.append(make(step.includes('\n') ? 'pre' : 'p', step));
      card.append(details);
      if (app.managed) card.append(controls(app));
      return card;
    }));
  }

  (async () => {
    try {
      token = (await (await fetch('/api/session')).json()).token;
      await Promise.all([poll(), apps()]);
    } catch (error) { $('#operator-error').textContent = error.message; }
  })();
})();
