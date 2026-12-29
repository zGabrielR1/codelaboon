// Agent mode: the chat drives a coding agent's session, with its tools.
(() => {
  const $ = s => document.querySelector(s);
  const toolbar = $('main>.toolbar');
  const make = (tag, props) => Object.assign(document.createElement(tag), props);
  const mode = make('input', { type: 'checkbox', id: 'agent-mode' });
  const agent = make('select', { id: 'agent-kind' });
  agent.append(new Option('OpenCode (your setup)', 'opencode'), new Option("OpenCode + Codelaboon's models", 'codelaboon'), new Option('Claude Code (your setup)', 'claude'));
  const session = make('input', { type: 'text', id: 'agent-session', maxLength: 200, placeholder: 'New, or paste a session ID' });
  session.setAttribute('list', 'agent-sessions');
  const known = make('datalist', { id: 'agent-sessions' });
  const auto = make('input', { type: 'checkbox', id: 'agent-auto' });
  const labelled = (text, control, title) => {
    const label = make('label', { title: title || '' });
    label.append(text, control);
    return label;
  };
  const modeLabel = labelled('Agent', mode, 'Let a coding agent work in your project folder');
  const fields = [
    labelled('Runs', agent),
    labelled('Session', session),
    labelled('Auto-approve', auto, 'Run actions without asking, except ones your settings deny'),
  ];
  const others = make('select', { id: 'agent-busy', title: 'Sessions that are working now; pick one to read it' });
  others.hidden = true;
  const runs = make('div', { id: 'agent-runs' });
  runs.hidden = true;
  toolbar.append(modeLabel, ...fields, known, others, runs);
  // Tasks handed out by other agents, other tabs or the command line.
  function showRuns(running) {
    const elsewhere = running.filter(row => row.run !== job);
    runs.hidden = !elsewhere.length;
    if (runs.contains(document.activeElement)) return;
    runs.replaceChildren(...elsewhere.map(row => {
      const line = make('div', { className: 'agent-run' });
      const where = (row.project || '').split(/[\\/]/).filter(Boolean).pop() || '';
      const text = make('span', { textContent: row.agent + ' in ' + where + ': ' + (row.task || ''), title: row.project || '' });
      const view = make('button', { type: 'button', textContent: 'View', disabled: !row.session });
      view.onclick = () => open(row);
      const stop = make('button', { type: 'button', textContent: 'Stop' });
      stop.onclick = async () => {
        stop.disabled = true;
        try { await post('/api/agent/stop', { id: row.run }); } catch (error) { showError(error.message); }
      };
      line.append(text, view, stop);
      return line;
    }));
  }
  function open(row) {
    if (busy) return;
    agent.value = row.agent;
    session.value = row.session || row.id;
    $('#chat-project').value = row.project;
    show();
    loadSession();
  }
  let working = [];
  // Who else is busy, in any project, whether or not this page started it.
  async function activity() {
    if (!mode.checked) { others.hidden = runs.hidden = true; return; }
    let data;
    try { data = await get('/api/agent/activity', {}); } catch { return; }
    working = data.working;
    showRuns(data.running);
    others.hidden = !working.length;
    if (document.activeElement === others) return;
    others.replaceChildren(new Option(working.length + ' working now', ''),
      ...working.map((row, index) => new Option(row.agent + ' · ' + (row.title || row.id).slice(0, 40), index)));
  }
  others.onchange = () => { if (working[others.value]) open(working[others.value]); };
  setInterval(activity, 5000);
  // Agents present on this computer, and the ones added with `codelaboon agent add`.
  async function listAgents() {
    const data = await get('/api/agent/list', {});
    const chosen = agent.value;
    agent.replaceChildren(...Object.entries(data.agents).map(([name, label]) => new Option(label, name)));
    if (data.agents[chosen]) agent.value = chosen;
  }

  const headers = () => ({ 'Content-Type': 'application/json', 'X-Codelaboon-Token': token });
  const get = (path, query) => api(path + '?' + new URLSearchParams(query), { headers: headers() });
  const post = (path, body) => api(path, { method: 'POST', headers: headers(), body: JSON.stringify(body) });
  const project = () => $('#chat-project').value.trim();
  let job = '';

  function show() {
    const on = mode.checked;
    for (const field of fields) field.hidden = !on;
    // Your own agents pick their model from their own settings.
    const own = on && !agent.value.startsWith('codelaboon');
    $('#provider').closest('label').hidden = own;
    $('#model').closest('label').hidden = own;
    $('#connection').hidden = own;
    document.body.classList.toggle('agent-mode', on);
    $('#prompt').placeholder = on ? 'Tell the agent what to do…' : 'Ask, build, explore…';
    if (on && !busy) $('#send').disabled = false;
  }

  async function listSessions() {
    try {
      const data = await get('/api/agent/sessions', { agent: agent.value, project: project() });
      known.replaceChildren(...data.sessions.map(row => new Option(row.title, row.id)));
    } catch { known.replaceChildren(); }
  }

  async function loadSession() {
    if (busy || !session.value.trim()) return;
    showError('');
    $('#compose-label').textContent = 'Reading the session…';
    try {
      const data = await get('/api/agent/history', { agent: agent.value, session: session.value, project: project() });
      session.value = data.session;
      if (data.project) $('#chat-project').value = data.project;
      const id = 'agent:' + data.session;
      const existing = sessions.find(s => s.id === id);
      current = Object.assign(existing || { id }, {
        title: data.title, provider: $('#provider').value, model: $('#model').value,
        project: data.project, messages: data.messages, seen: data.messages.length,
        agent: { kind: agent.value, session: data.session },
      });
      if (!existing) sessions.unshift(current);
      persist();
      render();
      $('#thread').scrollTop = $('#thread').scrollHeight;
    } catch (error) {
      showError(error.message);
    } finally {
      $('#compose-label').textContent = 'The agent saves this session';
    }
  }

  const markdown = events => events.map(event =>
    event.kind === 'text' ? event.text
      : event.kind === 'tool' ? '> `' + event.name + '` ' + event.detail + (event.status === 'error' ? ' (failed)' : '')
        : '**Error:** ' + event.text).join('\n\n');

  // The message, with whatever this agent's session has not seen of the conversation.
  async function handover(chat, text) {
    const seen = chat.seen ?? (chat.agent?.session ? chat.messages.length : 0);
    const unseen = chat.messages.slice(seen);
    if (!unseen.length) return text;
    const written = rows => rows.map(m => (m.role === 'user' ? 'User: ' : 'Assistant: ') + m.content).join('\n\n');
    let transcript = written(unseen);
    if (transcript.length > 24000) {
      // Summarised by the chat's model, only when that is also the model the agent uses.
      const keep = keepFrom(chat.messages, seen);
      let summary = chat.summary && chat.summary.upto > seen && chat.summary.upto <= chat.messages.length ? chat.summary : null;
      if (!summary && keep > seen && agent.value.startsWith('codelaboon')) {
        $('#compose-label').textContent = 'Summarising earlier messages…';
        const made = await summarize($('#provider').value, $('#model').value, chat.summary?.text, chat.messages.slice(seen, keep));
        if (made) summary = chat.summary = { upto: keep, text: made };
      }
      transcript = summary
        ? 'Summary of the earlier messages:\n' + summary.text + '\n\n' + written(chat.messages.slice(summary.upto)).slice(-12000)
        : '[earlier part left out]\n' + transcript.slice(-24000);
    }
    return 'This conversation started in Codelaboon web chat. Use it as context.\n\n<conversation>\n'
      + transcript + '\n</conversation>\n\n' + text;
  }

  async function work(text) {
    if (!current || current.taskId) newChat();
    const chat = current;
    busy = true;
    $('#send').disabled = true;
    const message = await handover(chat, text);
    $('#stop').hidden = false;
    $('#prompt').value = '';
    showError('');
    chat.agent = { kind: agent.value, session: session.value.trim() };
    chat.project = project();
    chat.messages.push({ role: 'user', content: text });
    const reply = { role: 'assistant', content: 'Starting the agent…', route: agent.selectedOptions[0].text };
    chat.messages.push(reply);
    if (!sessions.includes(chat)) { chat.title = text.slice(0, 45); sessions.unshift(chat); }
    const draw = () => {
      if (current !== chat) return;
      const thread = $('#thread');
      const atBottom = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 100;
      render();
      if (atBottom) thread.scrollTop = thread.scrollHeight;
    };
    render();
    $('#thread').scrollTop = $('#thread').scrollHeight;
    const events = [];
    const started = Date.now();
    try {
      let model = '';
      if (agent.value.startsWith('codelaboon')) {
        const provider = $('#provider').value;
        model = 'codelaboon/' + (provider === 'free' ? 'free' : provider + '/' + $('#model').value);
      }
      let state = await post('/api/agent/send', {
        agent: agent.value, message, session: chat.agent.session,
        project: chat.project, model, auto: auto.checked,
      });
      job = state.job;
      for (;;) {
        events.push(...state.events);
        chat.agent.session = state.session || chat.agent.session;
        chat.project = state.project;
        const seconds = Math.round((Date.now() - started) / 1000);
        reply.content = [markdown(events), state.done ? '' : '*Working · ' + seconds + ' s*'].filter(Boolean).join('\n\n')
          || 'The agent finished without a reply.';
        $('#compose-label').textContent = state.done ? 'The agent saves this session' : 'The agent is working…';
        draw();
        if (state.done) break;
        await new Promise(resolve => setTimeout(resolve, 1000));
        state = await get('/api/agent/job', { id: job, after: events.length });
      }
      // An agent without sessions starts fresh each time, so it is told everything again.
      chat.seen = chat.agent.session ? chat.messages.length : 0;
      if (current === chat) session.value = chat.agent.session;
    } catch (error) {
      if (!events.length) {
        chat.messages.splice(-2, 2);
        if (!$('#prompt').value) $('#prompt').value = text;
        draw();
      }
      showError(error.message);
    } finally {
      job = '';
      busy = false;
      $('#stop').hidden = true;
      $('#send').disabled = false;
      persist();
      $('#prompt').focus();
      listSessions();
    }
  }

  // Keeps the conversation when what answers it changes.
  function carry() {
    session.value = '';
    if (!current || current.taskId) return newChat();
    delete current.agent;
    delete current.seen;
    if (mode.checked && current.messages.length) {
      current.agent = { kind: agent.value, session: '' };
      $('#compose-label').textContent = 'The agent gets this conversation with your next message';
    } else {
      $('#compose-label').textContent = 'History is saved in this browser';
    }
    if (sessions.includes(current)) persist();
  }

  mode.onchange = async () => {
    // A conversation goes on with the model it was using.
    if (mode.checked && current?.messages.length && !current.taskId) agent.value = 'codelaboon';
    carry();
    show();
    if (!mode.checked) return;
    try { await listAgents(); } catch (error) { showError(error.message); }
    show();
    listSessions();
    activity();
  };
  agent.onchange = () => { carry(); show(); listSessions(); };
  // Another model for an agent carries on the same conversation.
  const plainProvider = $('#provider').onchange;
  $('#provider').onchange = () => (mode.checked ? loadModels() : plainProvider());
  session.onchange = loadSession;
  $('#chat-project').addEventListener('change', () => { if (mode.checked) listSessions(); });
  $('#stop').addEventListener('click', () => { if (job) post('/api/agent/stop', { id: job }).catch(e => showError(e.message)); });
  // Makes a saved chat into an agent session now, without typing a message for it.
  let stopped = false;
  let failure = '';
  const ASK = 'Reply with one line on where this conversation stands. Do not use any tools.';
  async function convert(chat) {
    mode.checked = true;
    agent.value = 'codelaboon';
    current = chat;
    $('#provider').value = chat.provider;
    await loadModels(chat.model);
    $('#chat-project').value = chat.project || project();
    chat.agent = { kind: agent.value, session: '' };
    delete chat.seen;
    session.value = '';
    show();
    render();
    const draft = $('#prompt').value;
    const before = chat.messages.length;
    await work(ASK);
    $('#prompt').value = draft;
    const done = chat.messages.length > before && !!chat.agent.session
      && !chat.messages.at(-1).content.includes('**Error:** ');
    if (!done) {
      failure = (chat.messages.at(-1)?.content.split('**Error:** ')[1] || $('#error').textContent
        || 'The agent did not answer.').split('\n')[0];
      // A provider's error often arrives as a printed object; show its message alone.
      failure = (failure.match(/['"]message['"]: ?(['"])(.*?)\1/)?.[2] || failure).slice(0, 200);
      // Agents open a session before the model can refuse, so leave the chat as it was
      // either way: it can then be converted again.
      chat.messages.length = before;
      delete chat.agent;
      session.value = '';
      render();
    }
    persist();
    return done;
  }
  // Before rc.176 a failed conversion kept its prompt, error and empty session.
  function repair() {
    const stuck = sessions.filter(s => !s.taskId && s.messages?.at(-2)?.content === ASK
      && s.messages.at(-1).content.includes('**Error:** '));
    if (!stuck.length) return;
    for (const chat of stuck) { chat.messages.length -= 2; delete chat.agent; delete chat.seen; }
    if (stuck.includes(current)) { session.value = ''; render(); }
    persist();
  }
  const waiting = () => {
    repair();
    return sessions.filter(s => !s.taskId && !s.archived && !s.agent?.session && s.messages?.length);
  };
  async function convertAll(chats) {
    if (busy || !chats.length) return showError(chats.length ? '' : 'There is no chat to turn into an agent session.');
    stopped = false;
    let made = 0;
    let inARow = 0;
    const missed = [];
    for (const chat of chats) {
      const done = await convert(chat);
      if (done) { made++; inARow = 0; }
      if (stopped) break;
      if (done) continue;
      missed.push(chat.title);
      if (++inARow === 3) break; // The model or provider is down; do not spend more on it.
    }
    if (chats.length > 1) $('#compose-label').textContent = 'Turned ' + made + ' of ' + chats.length + ' chats into agent sessions';
    if (missed.length) showError('Not converted: ' + missed.join(', ') + '. ' + failure
      + (inARow === 3 && made + missed.length < chats.length ? ' Stopped after three failures in a row.' : ''));
  }
  const action = (id, text, chosen) => {
    const button = make('button', { type: 'button', id, textContent: text });
    button.onclick = () => { button.closest('details').open = false; chosen(); };
    document.querySelector('.action-menu').append(button);
  };
  action('to-agent', 'Turn into agent session', () => convertAll(waiting().filter(s => s === current)));
  action('all-to-agent', 'Turn all chats into agent sessions', () => {
    const chats = waiting();
    if (!chats.length || confirm('Turn ' + chats.length + ' chats into agent sessions? Each sends one short prompt '
      + 'with the chat to its model, which uses quota or credits.')) convertAll(chats);
  });
  $('#stop').addEventListener('click', () => { stopped = true; });

  // Before the chat's own handlers, which send to a model without tools.
  $('#composer').addEventListener('submit', event => {
    if (!mode.checked) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const text = $('#prompt').value.trim();
    if (!busy && text) work(text);
  }, true);
  // Opening a saved conversation puts the controls back the way it needs them.
  const plainRender = render;
  render = function () {
    plainRender();
    if (busy) return;
    const saved = current?.agent;
    if (saved) {
      mode.checked = true;
      agent.value = saved.kind;
      session.value = saved.session;
    } else if (current?.messages.length) {
      mode.checked = false;
    }
    show();
  };
  const plainNewChat = newChat;
  newChat = function () { if (!busy) session.value = ''; plainNewChat(); };
  $('#new').onclick = newChat;
  show();
})();
