// Mission progress, review decisions and the task notepad, plus the mission form fields.
window.TaskExtra = (() => {
  const $ = selector => document.querySelector(selector);
  const make = (tag, text, className) => {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  };
  let helpers = null, shown = '', signature = '';

  const toggle = $('#task-mission');
  toggle?.addEventListener('change', () => {
    $('#mission-options').hidden = !toggle.checked;
    $('#task-cycles').disabled = toggle.checked;
    $('#task-cycles').value = toggle.checked ? 0 : 1;
    $('#task-interval').value = toggle.checked ? 5 : 300;
  });

  function roleModels() {
    const roles = {};
    for (const line of $('#mission-roles').value.split('\n').map(item => item.trim()).filter(Boolean)) {
      const [role, ...rest] = line.split('=');
      if (!role.trim() || !rest.join('=').trim()) throw Error('Write each worker type as ROLE=PROVIDER/MODEL.');
      roles[role.trim().toLowerCase()] = rest.join('=').trim();
    }
    return roles;
  }

  function formValues() {
    if (!toggle?.checked) return { autonomous: false };
    return {
      role_models: roleModels(),
      autonomous: true,
      cycles: 0,
      models: $('#mission-models').value.split(/[\n,]/).map(line => line.trim()).filter(Boolean),
      orchestrator_model: $('#mission-orchestrator').value.trim(),
      hourly_limit: Number($('#mission-limit').value || 0),
    };
  }

  async function post(path, body) {
    return helpers.api(path, { method: 'POST', body: JSON.stringify(body) });
  }

  function button(text, action) {
    const element = make('button', text);
    element.type = 'button';
    element.onclick = async () => {
      element.disabled = true;
      try { await action(); helpers.refresh(); } catch (error) { helpers.notice(error.message); }
      element.disabled = false;
    };
    return element;
  }

  function mission(panel, row) {
    panel.append(make('h3', 'Assignment ' + row.number + ': ' + (row.directive?.title || '')));
    panel.append(make('p', row.directive?.instruction || ''));
    panel.append(make('p', 'Role ' + (row.directive?.role || 'coder') + ' \u00b7 orchestrator ' +
      (row.orchestrator_model || 'first available') + ' \u00b7 models ' + (row.models || []).join(', '), 'field-note'));
    if (row.note) panel.append(make('p', row.note, 'field-note'));
    const history = make('ol', undefined, 'mission-history');
    for (const item of [...(row.history || [])].reverse()) {
      history.append(make('li', item.number + '. ' + item.title + ' \u00b7 ' + item.model + ' \u00b7 ' + item.outcome));
    }
    panel.append(history);
  }

  async function notepad(panel, task) {
    const details = make('details');
    details.append(make('summary', 'Task notepad'));
    const list = make('dl', undefined, 'policy-values');
    const form = make('form', undefined, 'notepad-form');
    const key = make('input');
    key.placeholder = 'Key';
    key.required = true;
    key.maxLength = 128;
    const value = make('input');
    value.placeholder = 'Value (empty removes the key)';
    value.maxLength = 4000;
    form.append(key, value, make('button', 'Save'));
    const draw = values => {
      list.replaceChildren();
      for (const [name, text] of Object.entries(values || {})) list.append(make('dt', name), make('dd', String(text)));
    };
    form.onsubmit = async event => {
      event.preventDefault();
      try {
        const result = await post('/api/tasks/notepad', { task: task.id, op: value.value ? 'set' : 'delete', key: key.value, value: value.value });
        draw(result.values);
        form.reset();
      } catch (error) { helpers.notice(error.message); }
    };
    details.ontoggle = async () => {
      if (!details.open) return;
      try { draw((await post('/api/tasks/notepad', { task: task.id, op: 'list' })).values); }
      catch (error) { helpers.notice(error.message); }
    };
    details.append(list, form);
    panel.append(details);
  }

  function render(task, next) {
    helpers = next;
    const anchor = $('#task-activity');
    if (!anchor) return;
    let panel = $('#task-extra');
    const stamp = JSON.stringify([task.id, task.mission, !!task.review, task.blocked]);
    if (panel && shown === task.id && signature === stamp) return;
    if (!panel) {
      panel = make('div');
      panel.id = 'task-extra';
      anchor.before(panel);
    }
    shown = task.id;
    signature = stamp;
    panel.replaceChildren();
    const actions = make('div', undefined, 'task-controls');
    const control = (action, message) => () => post('/api/tasks/control', { task: task.id, action, message });
    if (task.review) {
      actions.append(button('Approve', control('approve')), button('Request changes', async () => {
        const message = prompt('What should change?');
        if (message) await control('request-changes', message)();
      }));
    }
    actions.append(task.blocked ? button('Unblock', control('unblock')) : button('Block', async () => {
      const message = prompt('Why is this task blocked?');
      if (message !== null) await control('block', message)();
    }));
    panel.append(actions);
    if (task.mission) {
      const box = make('section', undefined, 'mission');
      mission(box, task.mission);
      panel.append(box);
    }
    notepad(panel, task);
  }

  return { formValues, render };
})();
