// Connections page: add chat websites, and encrypted export/import.
'use strict';
(() => {
  const $ = selector => document.querySelector(selector);
  let token = '';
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
  const KEYS = ['composer', 'send', 'response', 'stop', 'signedOut', 'modelSwitcher', 'modelItem'];

  async function refresh() {
    const { sites } = await call('/api/web-providers');
    const list = $('#web-provider-list');
    list.replaceChildren(...sites.map(site => {
      const row = document.createElement('div');
      row.className = 'connection-row';
      const name = document.createElement('span');
      name.className = 'connection-name';
      name.textContent = site.name;
      const detail = document.createElement('span');
      detail.className = 'connection-status';
      detail.textContent = site.url + (Object.keys(site.selectors).length ? ' · custom selectors' : ' · automatic detection');
      const actions = document.createElement('span');
      actions.className = 'card-actions';
      for (const [text, run] of [['Edit', () => edit(site)], ['Remove', async () => {
        if (!confirm('Remove ' + site.name + '? Its browser profile stays on disk.')) return;
        await call('/api/web-providers/remove', { id: site.id });
        location.reload();
      }]]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = text;
        button.onclick = () => Promise.resolve(run()).catch(error => { $('#web-provider-status').textContent = error.message; });
        actions.append(button);
      }
      row.append(name, detail, actions);
      return row;
    }));
  }

  function edit(site) {
    $('#web-provider-form').dataset.id = site.id;
    $('#web-provider-name').value = site.name;
    $('#web-provider-url').value = site.url;
    $('#web-provider-context').value = site.context_chars;
    for (const key of KEYS) $('#selector-' + key).value = (site.selectors[key] || []).join('\n');
    $('#web-provider-details').open = true;
    $('#web-provider-name').focus();
  }

  $('#web-provider-form').onsubmit = async event => {
    event.preventDefault();
    const form = $('#web-provider-form');
    const selectors = {};
    for (const key of KEYS) {
      const values = $('#selector-' + key).value.split('\n').map(line => line.trim()).filter(Boolean);
      if (values.length) selectors[key] = values;
    }
    try {
      await call('/api/web-providers', {
        id: form.dataset.id || '', name: $('#web-provider-name').value, url: $('#web-provider-url').value,
        context_chars: Number($('#web-provider-context').value) || null, selectors,
      });
      // Reload so the new website appears under Website accounts.
      location.reload();
    } catch (error) { $('#web-provider-status').textContent = error.message; }
  };

  $('#vault-export').onclick = async () => {
    const status = $('#vault-status');
    const passphrase = $('#vault-passphrase').value;
    if (passphrase !== $('#vault-repeat').value) { status.textContent = 'The passphrases differ.'; return; }
    status.textContent = 'Encrypting…';
    try {
      const value = await call('/api/vault/export', { passphrase, cookies: $('#vault-cookies').checked });
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([value.data], { type: 'application/octet-stream' }));
      link.download = 'codelaboon-' + new Date().toISOString().slice(0, 10) + '.cbx';
      link.click();
      URL.revokeObjectURL(link.href);
      status.textContent = ['Exported ' + value.files + ' files and ' + value.sites.length + ' website sign-ins.', ...value.notes].join(' ');
    } catch (error) { status.textContent = error.message; }
  };

  $('#vault-import').onclick = async () => {
    const status = $('#vault-status');
    const file = $('#vault-file').files[0];
    if (!file) { status.textContent = 'Choose an export file first.'; return; }
    status.textContent = 'Decrypting…';
    try {
      const value = await call('/api/vault/import', {
        data: await file.text(), passphrase: $('#vault-passphrase').value, overwrite: $('#vault-overwrite').checked,
      });
      status.textContent = ['Restored ' + value.files.length + ' files and ' + value.sites.length + ' website sign-ins.',
        value.kept.length ? 'Kept existing: ' + value.kept.join(', ') + '.' : '', ...value.notes].join(' ');
    } catch (error) { status.textContent = error.message; }
  };

  (async () => {
    try { token = (await (await fetch('/api/session')).json()).token; await refresh(); }
    catch (error) { $('#web-provider-status').textContent = error.message; }
  })();
})();
