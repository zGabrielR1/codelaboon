// A small Markdown renderer that only builds text nodes and known elements, so
// model output can never inject markup or script.
window.renderMarkdown = (target, source) => {
  const inline = (element, text) => {
    const pattern = /`([^`\n]+)`|\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
    let last = 0, match;
    while ((match = pattern.exec(text))) {
      element.append(text.slice(last, match.index));
      let node;
      if (match[1] !== undefined) { node = document.createElement('code'); node.textContent = match[1]; }
      else if (match[2] !== undefined) { node = document.createElement('strong'); node.textContent = match[2]; }
      else {
        node = document.createElement('a');
        node.href = match[4];
        node.target = '_blank';
        node.rel = 'noopener noreferrer';
        node.textContent = match[3] + ' (' + new URL(match[4]).hostname + ')';
      }
      element.append(node);
      last = pattern.lastIndex;
    }
    element.append(text.slice(last));
  };
  const add = (tag, text, parent = target) => {
    const element = document.createElement(tag);
    inline(element, text);
    parent.append(element);
    return element;
  };
  String(source).split(/```[^\n]*\n([\s\S]*?)```/g).forEach((part, index) => {
    if (index % 2) {
      const pre = document.createElement('pre');
      pre.textContent = part;
      target.append(pre);
      return;
    }
    let paragraph = [], list = null;
    const flush = () => {
      if (paragraph.length) add('p', paragraph.join('\n'));
      paragraph = [];
    };
    for (const line of part.split('\n')) {
      const heading = /^(#{1,4})\s+(.*)/.exec(line);
      const item = /^\s*(?:([-*])|(\d+)\.)\s+(.*)/.exec(line);
      if (line.startsWith('> ')) {
        flush(); list = null;
        add('blockquote', line.slice(2));
      } else if (heading) {
        flush(); list = null;
        add('h' + Math.min(heading[1].length + 2, 5), heading[2]);
      } else if (item) {
        flush();
        const tag = item[1] ? 'UL' : 'OL';
        if (list?.tagName !== tag) {
          list = document.createElement(tag);
          if (item[2]) list.start = Number(item[2]);
          target.append(list);
        }
        add('li', item[3], list);
      } else if (!line.trim()) {
        flush(); list = null;
      } else {
        list = null;
        paragraph.push(line);
      }
    }
    flush();
  });
};
