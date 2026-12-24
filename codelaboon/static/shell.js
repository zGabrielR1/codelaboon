// One navigation rail and theme switch for every page.
(() => {
  const pages = [
    ['/', 'Chat', 'M4 4h16v12H9l-5 4z'],
    ['/tasks', 'Tasks', 'M9 5h12M9 12h12M9 19h12M2 5l2 2 3-4M2 12l2 2 3-4M2 19l2 2 3-4'],
    ['/engines', 'Engines', 'M4 4h16v7H4zM4 13h16v7H4zM8 7.5h.01M8 16.5h.01'],
    ['/connections', 'Connections', 'M9 15l6-6M8 11l-3 3a4 4 0 005 5l3-3M11 8l3-3a4 4 0 015 5l-3 3'],
    ['/news', 'News', 'M4 5h13v14H6a2 2 0 01-2-2zM17 8h3v9a2 2 0 01-2 2M7 9h7M7 13h7M7 17h4'],
    ['/desktop', 'Desktop', 'M3 4h18v12H3zM8 21h8M12 16v5'],
  ];
  const icon = path => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    line.setAttribute('d', path);
    svg.append(line);
    return svg;
  };
  const labelled = (element, path, text) => {
    const label = document.createElement('span');
    label.textContent = text;
    element.append(icon(path), label);
    return element;
  };
  const rail = document.createElement('nav');
  rail.id = 'rail';
  rail.setAttribute('aria-label', 'Workspace');
  const brand = document.createElement('a');
  brand.href = '/';
  brand.className = 'rail-brand';
  const logo = document.createElement('img');
  logo.src = '/logo.svg';
  logo.alt = '';
  logo.width = logo.height = 28;
  const name = document.createElement('span');
  name.textContent = 'codelaboon';
  brand.append(logo, name);
  rail.append(brand);
  for (const [href, text, path] of pages) {
    const link = labelled(document.createElement('a'), path, text);
    link.href = href;
    link.title = text;
    if (location.pathname === href) link.setAttribute('aria-current', 'page');
    rail.append(link);
  }
  const theme = labelled(document.createElement('button'), 'M12 4a8 8 0 100 16V4zM12 4a8 8 0 010 16', 'Theme');
  theme.id = 'theme';
  theme.type = 'button';
  theme.className = 'rail-end';
  const settings = labelled(document.createElement('button'), 'M4 7h10M18 7h2M4 17h4M12 17h8M16 5v4M10 15v4', 'Settings');
  settings.id = 'open-settings';
  settings.type = 'button';
  rail.append(theme, settings);
  document.body.prepend(rail);

  const light = () => { try { return localStorage.getItem('codelaboon.theme') === 'light'; } catch { return false; } };
  document.body.classList.toggle('light', light());
  theme.onclick = () => {
    const next = document.body.classList.toggle('light');
    try { localStorage.setItem('codelaboon.theme', next ? 'light' : 'dark'); } catch {}
  };
})();
