// Global workspace settings dialog, shared by Chat, Tasks, Connections and Desktop.
(() => {
  const dialog = document.createElement('dialog');
  dialog.id = 'global-settings-dialog';
  dialog.innerHTML = '<form id="global-settings-form"><div class="dialog-heading"><h2>Workspace settings</h2><button type="button" id="global-settings-close" aria-label="Close settings">Close</button></div>'
    + '<label>Free routing preset<select id="gs-preset"><option value="fast">Fast</option><option value="balanced">Balanced</option><option value="deep">Deep</option></select></label>'
    + '<label class="check-label"><input id="gs-model-checks" type="checkbox"> Verify free models in the background (model health checks)</label>'
    + '<label class="check-label"><input id="gs-metrics" type="checkbox"> Record routing metrics (latency/outcome learning)</label>'
    + '<label class="check-label"><input id="gs-full" type="checkbox"> Full tool permissions by default for new launches</label>'
    + '<label class="check-label"><input id="gs-updates" type="checkbox"> Check for Codelaboon updates on launch</label>'
    + '<label class="check-label"><input id="gs-watch" type="checkbox"> Show the browser window while website models work, so you can watch</label>'
    + '<label class="check-label"><input id="gs-agent-tools" type="checkbox"> Give launched engines tools to call and inspect other agents</label>'
    + '<label>Default project folder<input id="gs-project" type="text" maxlength="4096" placeholder="Used when creating tasks"></label>'
    + '<p class="field-note">Environment variables CODELABOON_MODEL_CHECKS, CODELABOON_METRICS, CODELABOON_WORK_PERMISSIONS and CODELABOON_UPDATE_CHECK override these values when set.</p>'
    + '<p id="gs-error" role="alert"></p><p id="gs-note" role="status"></p>'
    + '<div class="dialog-actions"><button type="button" id="gs-open-folder">Choose folder…</button><button type="button" id="gs-cancel">Cancel</button><button type="submit" id="gs-save" class="primary">Save settings</button></div></form>';
  document.body.append(dialog);
  const $ = s => dialog.querySelector(s);
  let tokenPromise = null;
  async function token() {
    if (!tokenPromise) tokenPromise = (async () => {
      const response = await fetch('/api/session');
      const data = await response.json();
      if (!response.ok) throw Error(data.error || 'Could not reach the workspace');
      return data.token;
    })();
    return tokenPromise;
  }
  async function request(path, body) {
    const value = await token();
    const response = await fetch(path, {
      method: body ? 'POST' : 'GET',
      headers: { 'Content-Type': 'application/json', 'X-Codelaboon-Token': value },
      ...(body ? { body: JSON.stringify(body) } : {})
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Settings request failed');
    return data;
  }
  function fill(values) {
    $('#gs-preset').value = values.routing_preset || 'balanced';
    $('#gs-model-checks').checked = values.model_checks !== false;
    $('#gs-metrics').checked = values.routing_metrics !== false;
    $('#gs-full').checked = values.full_access_default === true;
    $('#gs-updates').checked = values.update_checks !== false;
    $('#gs-watch').checked = values.browser_watch !== false;
    $('#gs-agent-tools').checked = values.agent_tools !== false;
    $('#gs-project').value = values.default_project || '';
  }
  async function open() {
    $('#gs-error').textContent = '';
    $('#gs-note').textContent = '';
    try {
      fill(await request('/api/settings'));
    } catch (e) {
      $('#gs-error').textContent = e.message;
    }
    dialog.showModal();
  }
  $('#gs-cancel').onclick = () => dialog.close();
  $('#gs-close')?.addEventListener('click', () => dialog.close());
  $('#global-settings-close').onclick = () => dialog.close();
  $('#gs-open-folder').onclick = async () => {
    $('#gs-error').textContent = '';
    try {
      const result = await request('/api/desktop', { action: 'pick_folder', path: $('#gs-project').value });
      if (result.path) $('#gs-project').value = result.path;
      $('#gs-note').textContent = result.message;
    } catch (e) {
      $('#gs-error').textContent = e.message;
    }
  };
  $('#global-settings-form').onsubmit = async event => {
    event.preventDefault();
    $('#gs-save').disabled = true;
    try {
      const saved = await request('/api/settings', {
        routing_preset: $('#gs-preset').value,
        model_checks: $('#gs-model-checks').checked,
        routing_metrics: $('#gs-metrics').checked,
        full_access_default: $('#gs-full').checked,
        update_checks: $('#gs-updates').checked,
        browser_watch: $('#gs-watch').checked,
        agent_tools: $('#gs-agent-tools').checked,
        default_project: $('#gs-project').value
      });
      fill(saved);
      $('#gs-error').textContent = '';
      $('#gs-note').textContent = 'Saved. Settings apply immediately where supported; reopening an engine applies launch-time settings.';
      window.dispatchEvent(new CustomEvent('codelaboon-settings-changed', { detail: saved }));
    } catch (e) {
      $('#gs-error').textContent = e.message;
    } finally {
      $('#gs-save').disabled = false;
    }
  };
  window.CodelaboonSettings = { open, request };
  for (const button of document.querySelectorAll('#open-settings')) {
    button.addEventListener('click', open);
  }
})();
