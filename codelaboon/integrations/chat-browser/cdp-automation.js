(() => {
  if (globalThis.__codelaboon) return;
  const GENERIC_RESPONSE = [
    '[data-role="assistant"]', '[data-testid*="assistant"]', '[data-testid*="response"]',
    'main [class*="message"]', 'main [class*="response"]', "main article",
  ];
  const GENERIC_STOP = [
    'button[aria-label*="stop" i]', 'button[aria-label*="停止"]',
    '[role="button"][aria-label*="stop" i]', '[role="button"][aria-label*="停止"]',
    'button[data-testid*="stop" i]',
  ];
  const KIMI = {
    label: "Kimi",
    composer: [
      '[data-testid="msh-chatinput-editor"]',
      '.chat-input-editor[contenteditable="true"]',
      '[contenteditable="true"][role="textbox"]',
      'textarea[placeholder*="Kimi" i]',
      "textarea:not([readonly])",
    ],
    send: [
      '[data-testid="msh-chatinput-send-button"]:not(:disabled)',
      'button[aria-label*="send" i]:not(:disabled)',
      'button[type="submit"]:not(:disabled)',
    ],
    response: ['[data-testid*="assistant"]', '[class*="markdown"]'],
    modelSwitcher: ['[data-testid="model-select-trigger"]'],
    modelItem: ['[data-testid="model-option"]'],
    stop: ['[data-testid*="stop" i]', 'button[aria-label*="stop" i]'],
    freshSelectors: [
      '[data-testid*="new-chat" i]',
      '[class*="new-chat" i]',
      '[aria-label*="new chat" i]',
    ],
  };
  const SITES = {
    "claude.ai": {
      label: "Claude.ai",
      composer: ['.tiptap[contenteditable="true"]', '[contenteditable="true"][role="textbox"]'],
      send: ['button[aria-label="Send message"]:not(:disabled)', 'button[data-testid="send-button"]:not(:disabled)'],
      response: [".font-claude-response", '[data-testid="assistant-message"]'],
      modelSwitcher: ['[data-testid="model-selector-dropdown"]'],
      stop: ['button[aria-label*="stop" i]', 'button[data-testid*="stop" i]'],
      fresh: true,
    },
    "www.kimi.com": KIMI,
    "kimi.com": KIMI,
    "gemini.google.com": {
      label: "Gemini",
      composer: ['rich-textarea .ql-editor[contenteditable="true"]', '[contenteditable="true"][role="textbox"]'],
      // Exact names: "Enviar arquivos" is the upload button.
      send: ['button[aria-label="Send message"]:not(:disabled)', 'button[aria-label="Enviar mensagem"]:not(:disabled)',
        "button.send-button:not(:disabled)"],
      response: ["model-response message-content", "model-response"],
      // The language label and buttons above each code block.
      excludeResponse: [".code-block-decoration"],
      stop: ['button[aria-label*="stop" i]', 'button[aria-label*="parar" i]', 'button[aria-label*="interromper" i]'],
      // Signed-out visitors get a chat box too.
      signedOut: ['a[href*="accounts.google.com/ServiceLogin"]'],
      strictSend: true,
      modelSwitcher: ['[data-test-id="bard-mode-menu-button"]'],
      freshSelectors: ['[data-test-id="new-chat-button"] a', 'a[aria-label="New chat"]', 'a[aria-label="Nova conversa"]'],
      freshPath: /^\/app\/[0-9a-z]+/,
    },
    "grok.com": {
      label: "Grok",
      composer: ['.tiptap[contenteditable="true"]', '[contenteditable="true"][role="textbox"]'],
      send: ['button[data-testid="chat-submit"]:not(:disabled)'],
      // Every message is such a bubble; only the user's own are labelled.
      response: ['[data-message-bubble]:not([data-testid="user-message"])'],
      // The first is a hidden heading naming the speaker.
      excludeResponse: ['[data-no-copy="true"]', '[data-testid="thinking-indicator"]', '[data-testid="response-footer-actions"]',
        '[data-testid="conversation-response-sources"]', '[data-testid="tool-call-message"]'],
      modelSwitcher: ["#model-select-trigger"],
      modelItem: ['[role="menuitemcheckbox"]'],
      stop: ['[data-testid="composer-stop"]'],
      // Signed-out visitors get a chat box too, but a sign-up card instead of a reply.
      signedOut: ['a[href^="/sign-in"]', '[data-testid="anon-paywall-sign-up-card"]'],
      strictSend: true,
      freshSelectors: ['a[href="/"]'],
      freshPath: /^\/c\//,
    },
    "muse.ai": {
      label: "Muse",
      composer: ["textarea:not([readonly])", '[contenteditable="true"][role="textbox"]'],
      send: ['button[aria-label*="send" i]:not(:disabled)', 'button[aria-label*="enviar" i]:not(:disabled)',
        'button[type="submit"]:not(:disabled)'],
      stop: ['button[aria-label*="stop" i]', 'button[aria-label*="parar" i]'],
      // The landing page asks for a phone number or email.
      signedOut: ['form input[placeholder*="email" i]'],
      freshSelectors: ['[aria-label*="new chat" i]', '[aria-label*="novo chat" i]'],
    },
    "chatgpt.com": {
      label: "ChatGPT",
      composer: ["#prompt-textarea", '[contenteditable="true"][role="textbox"]', "textarea:not([readonly])"],
      send: [
        'button[data-testid="send-button"]:not(:disabled)',
        "#composer-submit-button:not(:disabled)",
        'button[aria-label*="send" i]:not(:disabled)',
      ],
      response: ['[data-message-author-role="assistant"]'],
      stop: ['button[data-testid="stop-button"]', 'button[aria-label*="stop" i]'],
      // ChatGPT shows a chat box to signed-out visitors too.
      signedOut: ['[data-testid="login-button"]', '[data-testid="signup-button"]'],
      modelSwitcher: ['[data-testid="model-switcher-dropdown-button"]', 'button[aria-label*="model" i]'],
      freshSelectors: ['[data-testid="create-new-chat-button"]', '[aria-label*="new chat" i]'],
      freshPath: /^\/c\//,
    },
    "chat.deepseek.com": {
      label: "DeepSeek",
      composer: [
        "#chat-input",
        "textarea#chat-input",
        ".ds-scroll-area.ds-textarea textarea",
        ".ds-textarea textarea",
        'textarea[placeholder*="Message DeepSeek" i]',
        'textarea[placeholder*="DeepSeek" i]',
        'textarea[placeholder*="给 DeepSeek"]',
        '.ds-textarea [contenteditable="true"]',
        '[contenteditable="true"][role="textbox"]',
        "textarea:not([readonly])",
      ],
      send: [
        'button[type="submit"]:not(:disabled)',
        'form button[type="submit"]:not(:disabled)',
        'button[aria-label*="send" i]:not(:disabled)',
        'button[data-testid*="send" i]:not(:disabled)',
        '[role="button"][aria-label*="send" i]:not([aria-disabled="true"])',
        '.ds-textarea .ds-icon-button:not([aria-disabled="true"])',
      ],
      response: [
        ".ds-message .ds-markdown",
        ".ds-markdown",
        '[data-testid*="assistant"]',
        '[data-role="assistant"]',
        ".ds-message",
      ],
      excludeResponse: [".ds-think-content", ".ds-thought", '[class*="think-content"]'],
      stop: [
        'button[aria-label*="stop" i]',
        'button[aria-label*="停止"]',
        '[role="button"][aria-label*="stop" i]',
        '[role="button"][aria-label*="停止"]',
        'button[data-testid*="stop" i]',
        '.ds-icon-button[aria-label*="stop" i]',
        '.ds-icon-button[aria-label*="停止"]',
      ],
      freshSelectors: [
        '[data-testid*="new-chat" i]',
        '[class*="new-chat" i]',
        '[aria-label*="new chat" i]',
      ],
      freshPath: /^\/a\/chat\/s\//,
    },
    "chat.z.ai": {
      label: "GLM (Z.ai)",
      composer: [
        "#chat-input",
        "textarea#chat-input",
        ".chat-input textarea",
        'textarea[placeholder*="GLM" i]',
        'textarea[placeholder*="Message" i]',
        '[contenteditable="true"][role="textbox"]',
        "textarea:not([readonly])",
      ],
      send: [
        'button[type="submit"]:not(:disabled)',
        'button[aria-label*="send" i]:not(:disabled)',
        'button[data-testid*="send" i]:not(:disabled)',
      ],
      response: [
        ".markdown-body",
        '[class*="markdown"]',
        '[data-role="assistant"]',
        '[data-testid*="assistant"]',
      ],
      modelSwitcher: [".modelSelectorButton", 'button[id^="model-selector-"]'],
      // Plain buttons without a menu role.
      modelItem: ['button[aria-label="model-item"]'],
      stop: [
        'button[aria-label*="stop" i]',
        '[role="button"][aria-label*="stop" i]',
        'button[data-testid*="stop" i]',
      ],
      freshSelectors: [
        '[data-testid*="new-chat" i]',
        '[class*="new-chat" i]',
        '[aria-label*="new chat" i]',
      ],
    },
  };

  function config() {
    const base = SITES[location.hostname] || {};
    const override = globalThis.__codelaboonSiteOverride;
    const site = Object.assign({}, base, override && typeof override === "object" ? override : null);
    return site.label ? site : null;
  }

  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  async function until(predicate, timeout, error) {
    const end = Date.now() + timeout;
    while (Date.now() < end) {
      const value = predicate();
      if (value) return value;
      await sleep(150);
    }
    throw new Error(error);
  }
  const visible = el => {
    if (!el || el.disabled) return false;
    if (el.getAttribute && el.getAttribute("aria-disabled") === "true") return false;
    try {
      return el.getClientRects().length > 0;
    } catch (error) {
      return !el.hidden;
    }
  };
  function pick(selectors, root = document) {
    for (const selector of selectors || []) {
      let found;
      try {
        found = [...root.querySelectorAll(selector)].filter(visible);
      } catch (error) {
        continue;
      }
      if (found.length) return found[found.length - 1];
    }
    return null;
  }
  function site() {
    return config();
  }
  function genericComposer() {
    const areas = [...document.querySelectorAll(
      'textarea:not([readonly]), [contenteditable="true"]')]
      .filter(el => visible(el) && (el.tagName === "TEXTAREA" || el.getAttribute("role") === "textbox" || el.isContentEditable));
    return areas[areas.length - 1] || null;
  }
  function findComposer() {
    const current = site();
    if (!current) return null;
    const specific = current.composer ? pick(current.composer) : null;
    return specific || genericComposer();
  }
  // Keep code blocks fenced so tool calls and code survive the trip back, and headings marked:
  // engines reject a summary without the headings they asked for.
  function markdown(node) {
    if (node.nodeType === 3) return node.textContent;
    if (node.nodeType !== 1) return "";
    const tag = node.tagName;
    if (tag === "BUTTON" || tag === "SVG" || tag === "STYLE") return "";
    if (tag === "PRE") {
      const code = node.querySelector("code") || node;
      return "\n```\n" + code.textContent.replace(/\n$/, "") + "\n```\n";
    }
    if (tag === "BR") return "\n";
    const text = [...node.childNodes].map(markdown).join("");
    if (tag === "LI") return "- " + text.trim() + "\n";
    if (tag === "TD" || tag === "TH") return text.trim() + " | ";
    if (/^H[1-6]$/.test(tag)) return text.trim() ? `\n${"#".repeat(tag[1])} ${text.trim()}\n` : "";
    return /^(P|DIV|UL|OL|TR|TABLE|BLOCKQUOTE|SECTION)$/.test(tag) ? text + "\n" : text;
  }
  // "Thought for 3 seconds" style labels are page chrome, not part of the reply.
  const THOUGHT_LABEL = /^\s*(?:#+ )?(Thought for|Pensou por|Reasoned for|Pensado durante|已思考)[^\n]{0,40}\n+/i;
  // Heading Gemini adds for screen readers.
  const SPOKEN_LABEL = /^\s*(?:#+ )?(O Gemini disse|Gemini said)[ \t]*\n+/i;
  function nodeText(node) {
    return rawNodeText(node).replace(SPOKEN_LABEL, "").replace(THOUGHT_LABEL, "").trim();
  }
  function rawNodeText(node) {
    const current = site();
    const exclude = (current && current.excludeResponse) || [];
    const holds = selector => { try { return !!node.querySelector(selector); } catch (error) { return false; } };
    // Dropping parts means reading a copy, which has no layout: keep its line breaks by walking the markup.
    if (holds("pre,h1,h2,h3,h4,h5,h6") || exclude.some(holds)) {
      const clone = node.cloneNode(true);
      // Unlike innerText, walking the markup also reads hidden elements; drop them.
      const copies = [...clone.querySelectorAll("*")];
      [...node.querySelectorAll("*")].forEach((element, index) => {
        const style = getComputedStyle(element);
        if (style.display === "none" || style.visibility === "hidden") copies[index].remove();
      });
      for (const selector of exclude) {
        try { clone.querySelectorAll(selector).forEach(child => child.remove()); } catch (error) {}
      }
      return markdown(clone).replace(/\n{3,}/g, "\n\n").trim();
    }
    return ((node.innerText !== undefined ? node.innerText : node.textContent) || "").trim();
  }
  function collectResponseNodes(selectors) {
    let nodes;
    try {
      nodes = [...document.querySelectorAll(selectors.join(", "))];
    } catch (error) {
      return [];
    }
    const current = site();
    const exclude = (current && current.excludeResponse) || [];
    const userSelectors = [
      '[data-role="user"]', '[data-message-author-role="user"]',
      '[data-testid*="user-message" i]', '[class*="user-message" i]',
      '[class*="UserMessage"]', '[class*="request-message" i]',
    ];
    nodes = nodes.filter(el => {
      if (!visible(el)) return false;
      const text = ((el.innerText !== undefined ? el.innerText : el.textContent) || "").trim();
      if (!text) return false;
      if (exclude.some(selector => { try { return !!el.closest(selector); } catch (error) { return false; } })) return false;
      if (userSelectors.some(selector => { try { return !!el.closest(selector); } catch (error) { return false; } })) return false;
      return true;
    });
    return nodes.filter(node => !nodes.some(other => other !== node && other.contains(node)));
  }
  function responseNodes() {
    const current = site();
    const specific = current && current.response ? collectResponseNodes(current.response) : [];
    if (specific.length) return specific;
    // A guessed node holding the sent message is the whole conversation, not the reply.
    const own = seen ? ownMessage(bare(sentPrompt).slice(0, 60), findComposer()) : null;
    return collectResponseNodes(GENERIC_RESPONSE).filter(node => !own || !node.contains(own));
  }
  function isStopping() {
    const current = site();
    for (const selector of ((current && current.stop) || []).concat(GENERIC_STOP)) {
      let found;
      try {
        found = [...document.querySelectorAll(selector)].some(visible);
      } catch (error) {
        continue;
      }
      if (found) return true;
    }
    return false;
  }
  function findSend(composer, guess = true) {
    const current = site();
    let container = composer;
    for (let depth = 0; depth < 7 && container; depth++) {
      container = container.parentElement;
      if (!container) break;
      const specific = current && current.send ? pick(current.send, container) : null;
      if (specific) return specific;
      // A known send button that has not appeared yet must not be guessed at.
      if (current && current.strictSend) continue;
      const buttons = [...container.querySelectorAll(
        'button:not(:disabled), [role="button"]:not([aria-disabled="true"]), .ds-icon-button')]
        .filter(el => {
          if (el === composer || !visible(el)) return false;
          const meta = [
            el.getAttribute("aria-label") || "",
            el.getAttribute("title") || "",
            el.getAttribute("data-testid") || "",
          ].join(" ");
          return !/attach|upload|file|voice|microphone|mic|附件|语音|深度思考|联网搜索|think|search|web/i.test(meta);
        });
      const labelled = buttons.find(el => {
        const label = [
          el.getAttribute("aria-label") || "",
          el.getAttribute("title") || "",
          el.getAttribute("data-testid") || "",
          el.textContent || "",
        ].join(" ");
        // el.type is "submit" for every plain <button>; only trust a written one.
        return /send|发送|發送|submit|enviar mensagem/i.test(label) || el.getAttribute("type") === "submit";
      });
      if (labelled) return labelled;
      if (guess && buttons.length && depth >= 2) return buttons[buttons.length - 1];
    }
    const global = current && current.send ? pick(current.send) : null;
    return global || null;
  }
  function setText(composer, prompt) {
    composer.focus();
    if (composer.tagName === "TEXTAREA") {
      const prototype = HTMLTextAreaElement && HTMLTextAreaElement.prototype;
      const descriptor = prototype ? Object.getOwnPropertyDescriptor(prototype, "value") : null;
      if (descriptor && descriptor.set) descriptor.set.call(composer, prompt);
      else composer.value = prompt;
      try {
        composer.dispatchEvent(new InputEvent("input", { bubbles: true, data: prompt, inputType: "insertText" }));
      } catch (error) {
        composer.dispatchEvent(new Event("input", { bubbles: true }));
      }
      composer.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }
    let inserted = false;
    try {
      if (typeof document.execCommand === "function") {
        const range = document.createRange();
        range.selectNodeContents(composer);
        const selection = window.getSelection();
        if (selection) {
          selection.removeAllRanges();
          selection.addRange(range);
        }
        inserted = document.execCommand("insertText", false, prompt);
      }
    } catch (error) {
      inserted = false;
    }
    const currentText = (composer.innerText !== undefined ? composer.innerText : composer.textContent) || "";
    if (!inserted || !currentText.includes(prompt)) {
      try {
        composer.textContent = prompt;
      } catch (error) {
        composer.innerText = prompt;
      }
      for (const type of ["beforeinput", "input"]) {
        try {
          composer.dispatchEvent(new InputEvent(type, { bubbles: true, cancelable: true, data: prompt, inputType: "insertText" }));
        } catch (error) {
          composer.dispatchEvent(new Event(type, { bubbles: true, cancelable: true }));
        }
      }
    }
  }
  function pressEnter(composer) {
    for (const type of ["keydown", "keypress", "keyup"]) {
      composer.dispatchEvent(new KeyboardEvent(type, {
        key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true,
      }));
    }
  }
  async function startFresh() {
    const current = site();
    if (current.fresh) {
      if (responseNodes().length) throw new Error(`${current.label} did not open a new conversation.`);
      return;
    }
    const existing = current.freshPath && current.freshPath.test(location.pathname);
    // Only the site's own reply elements prove an old chat is open: the generic
    // guesses also match greetings on an empty home screen.
    const turns = () => current.response ? collectResponseNodes(current.response) : responseNodes();
    let fresh = pick(current.freshSelectors || []);
    if (!fresh) {
      fresh = [...document.querySelectorAll('button, a, [role="button"]')]
        .filter(visible)
        .find(el => /new chat|新对话|新對話|开启新对话|開啟新對話|新建对话|新建聊天|新的对话|新的聊天/i.test(
          [
            el.getAttribute("aria-label") || "",
            el.getAttribute("title") || "",
            el.textContent || "",
          ].join(" ")));
    }
    if (fresh && (existing || turns().length)) {
      fresh.click();
      await sleep(1000);
      await until(
        () => !turns().length,
        6000, `${current.label} did not open a new conversation.`
      );
    }
  }
  function loginPage(url) {
    try {
      const parsed = new URL(url);
      return /(^|\/)(login|sign[-_]?in|auth|oauth|sso|sign[-_]?up)(\/|$)/i.test(parsed.pathname) ||
        /(^|\.)(accounts|login|auth)\./i.test(parsed.hostname);
    } catch (error) {
      return false;
    }
  }
  const anyVisible = selectors => (selectors || []).some(selector => {
    try { return [...document.querySelectorAll(selector)].some(visible); } catch (error) { return false; }
  });
  function challenged() {
    return /just a moment|um momento|un momento|attention required|verify you are human/i.test(document.title || "") ||
      anyVisible(['iframe[src*="challenges.cloudflare.com"]', "#challenge-form", "#aliyunCaptcha-window-popup"]);
  }
  // A page that turns this browser away instead of serving the chat.
  const refused = () => /request could not be satisfied|access denied|you have been blocked/i.test(document.title || "");
  // A sign-in box opened over the chat, as guests get when they send.
  const signInPrompt = () => [...document.querySelectorAll('[role="dialog"], [aria-modal="true"], [class*="modal" i]')]
    .some(el => visible(el) && /\blog ?in\b|\bsign ?in\b|\u767b\u5f55/i.test(el.innerText || ""));
  const MENU_ENTRY = ['[role="menuitem"]', '[role="menuitemradio"]', '[role="menuitemcheckbox"]', '[role="option"]'];
  // Entries that open a further menu, such as "More models" or an effort level, are not models.
  const menuEntries = () => [...document.querySelectorAll((site().modelItem || MENU_ENTRY).join(", "))]
    .filter(el => !el.getAttribute("aria-haspopup"));
  const menuItems = () => menuEntries().filter(visible);
  const itemName = item => ((item.innerText || item.textContent || "").trim().split("\n")[0] || "").trim();
  // Only further menus named for models are opened; an effort level or a tools menu is left alone.
  const MORE_MODELS = /\b(more|other|all|legacy|older)\b.*\bmodels?\b|\b(mais|outros|m\u00e1s|otros) modelos\b|\bmodelos (anteriores|antigos)\b|\u66f4\u591a\u6a21\u578b|\u5176\u4ed6\u6a21\u578b/i;
  const moreEntries = () => [...document.querySelectorAll((site().modelItem || []).concat(MENU_ENTRY).join(", "))]
    .filter(el => el.getAttribute("aria-haspopup") && el.getClientRects().length && !disabledItem(el) &&
      MORE_MODELS.test(itemName(el)));
  async function openMore() {
    for (const entry of moreEntries()) {
      const before = shownItems().map(itemName).join("\n");
      const opened = () => shownItems().map(itemName).join("\n") !== before;
      // Menus open these on hover, on click or with the right arrow key.
      for (const open of [
        () => entry.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, pointerType: "mouse" })),
        () => entry.click(),
        () => entry.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })),
      ]) {
        open();
        await sleep(400);
        if (opened()) break;
      }
    }
  }
  async function openModelMenu() {
    const current = site();
    const button = pick((current && current.modelSwitcher) || []);
    if (!button) throw new Error(`${current.label} did not offer a model menu.`);
    // Radix menus open on pointerdown, others on click.
    button.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, button: 0 }));
    await sleep(200);
    if (!menuItems().length) button.click();
    await until(() => menuItems().length, 4000, `${current.label} model menu did not open.`);
  }
  async function closeMenu() {
    const open = menuItems()[0];
    if (!open) return;
    open.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await sleep(300);
    if (!menuItems().length) return;
    // This menu ignores the key; its own button closes it.
    const button = pick(site().modelSwitcher || []);
    if (button) button.click();
    await sleep(300);
  }
  // Sites grey out a model that is used up or needs another plan; those are not "visible" controls.
  const shownItems = () => menuEntries().filter(el => el.getClientRects().length);
  const disabledItem = el => el.disabled || el.getAttribute("aria-disabled") === "true" || el.hasAttribute("data-disabled");
  const chosenItem = el => ["aria-checked", "aria-selected", "data-selected"].some(name => el.getAttribute(name) === "true") ||
    el.getAttribute("data-state") === "checked";
  const LIMITED = /\blimit|\bl\u00edmite|\bresets?\b|\u4e0a\u9650|\u9650\u989d/i;
  function findItem(name) {
    const wanted = name.toLowerCase();
    const items = shownItems();
    const exact = items.filter(el => itemName(el).toLowerCase() === wanted);
    if (exact.length) return exact[0];
    // Part of a name counts only when it can mean one model.
    const partial = items.filter(el => itemName(el).toLowerCase().includes(wanted));
    return partial.length === 1 ? partial[0] : null;
  }
  async function selectModel(name) {
    const label = site().label;
    await openModelMenu();
    let item = findItem(name);
    let offered = shownItems().map(itemName);
    let nested = false;
    // A further menu can hold the exact name when the first one only has part of it.
    if ((!item || itemName(item).toLowerCase() !== name.toLowerCase()) && moreEntries().length) {
      const first = offered;
      await openMore();
      offered = [...new Set(first.concat(shownItems().map(itemName)))];
      item = findItem(name);
      nested = !!item && !first.includes(itemName(item));
      // A menu that replaces its entries hides the first ones; go back for them.
      if (!item) {
        await closeMenu();
        await openModelMenu();
        item = findItem(name);
      }
    }
    if (!item) {
      offered = offered.filter(Boolean).join(", ");
      await closeMenu();
      throw new Error(`${label} has no single model named ${name}. Offered: ${offered}`);
    }
    if (disabledItem(item)) {
      const said = squash(item.innerText).slice(0, 160);
      await closeMenu();
      const error = new Error(`${label} does not let this account use ${name} now: "${said}"`);
      error.usageLimit = LIMITED.test(said);
      throw error;
    }
    if (chosenItem(item)) {
      await closeMenu();
      await sleep(200);
      return;
    }
    const exact = itemName(item);
    item.click();
    await sleep(500);
    // A click can open an upgrade offer and leave the old model in place, which would then answer.
    if (!menuItems().length) {
      try {
        await openModelMenu();
      } catch (error) {
        return;  // The menu cannot be read again; the site gives no sign of a failure.
      }
    }
    // A model from a further menu is only marked there, unless the first menu shows it.
    if (nested && !shownItems().some(chosenItem)) await openMore();
    const other = () => {
      const chosen = shownItems().filter(chosenItem).map(itemName);
      return chosen.length && !chosen.includes(exact) ? chosen[0] : "";
    };
    try {
      await until(() => !other(), 2000, "unchanged");
    } catch (error) {
      const kept = other();
      await closeMenu();
      if (kept) throw new Error(`${label} kept using ${kept} instead of ${exact}. This account may not include it.`);
    }
    await closeMenu();
    await sleep(200);
  }
  async function models() {
    try {
      await openModelMenu();
      const first = menuItems().map(itemName);
      await openMore();
      const names = [...new Set(first.concat(menuItems().map(itemName)).filter(Boolean))];
      await closeMenu();
      return { ok: true, models: names };
    } catch (error) {
      return { ok: false, models: [], error: error.message || String(error) };
    }
  }
  // Fallback for pages whose markup matches no selector: what appeared after sending.
  let seen = null;
  let sentPrompt = "";
  let sentAt = 0;
  const squash = text => String(text || "").replace(/\s+/g, " ").trim();
  // Letters and digits only: pages re-render line breaks and punctuation in
  // the sent message, so those cannot be relied on to recognise it.
  const bare = text => String(text || "").replace(/[^\p{L}\p{N}]+/gu, "");
  const CHROME = 'nav,aside,header,footer,button,form,textarea,input,script,style,svg,[role="button"],' +
    '[role="navigation"],[role="alert"],[role="status"],[role="banner"],[role="complementary"],[role="dialog"]';
  // A status label is not a reply. Pages that animate one can hold it twice ("PensandoPensando"),
  // and a finished "thought for N seconds" heading can be all there is before the answer starts.
  const PLACEHOLDER = /^(?:(?:#+ )?(?:thinking|pensando|typing|digitando|generating|gerando|searching|working|思考中|正在思考)[.\u2026\s]*)+$|^(?:#+ )?(?:thought for|reasoned for|pensou por|pensado (?:por|durante)|已思考)[^\n]{0,40}$/i;
  function remember(prompt) {
    seen = new WeakSet([...document.querySelectorAll("body *")].filter(el => squash(el.textContent)));
    sentPrompt = squash(prompt);
    sentAt = Date.now();
  }
  function textWithoutChrome(node) {
    const clone = node.cloneNode(true);
    clone.querySelectorAll(CHROME).forEach(child => child.remove());
    return markdown(clone).replace(/\n{3,}/g, "\n\n").replace(THOUGHT_LABEL, "").trim();
  }
  // Date stamps and screen-reader labels that chat pages put between messages.
  const STAMP = /^(\d{1,2}:\d{2}|\d{1,2} (de )?\p{L}{3,}\.?,? (às )?\d{1,2}:\d{2})$/u;
  const SPEAKER = /^(Mensagem do Assistant|Assistant message|Message from (the )?assistant):\s*/i;
  const tidy = text => text.split("\n").filter(line => !STAMP.test(line.trim()))
    .map(line => line.replace(SPEAKER, "")).join("\n").trim();
  // The first new element showing the prompt is the message just sent; a reply
  // that quotes it comes later. The main region keeps sidebar titles out.
  function ownMessage(probe, composer) {
    const holds = el => bare(el.textContent).includes(probe) && !(composer && (el.contains(composer) || composer.contains(el)));
    const root = document.querySelector("main") || document.body;
    return [...root.querySelectorAll("*")].find(el =>
      !seen.has(el) && holds(el) && ![...el.children].some(holds)) || null;
  }
  async function settle() {
    // A long chat keeps loading history after the chat box appears.
    let last = -1;
    let same = 0;
    for (let tries = 0; tries < 40 && same < 6; tries++) {
      const length = document.body.textContent.length;
      same = length === last ? same + 1 : 0;
      last = length;
      await sleep(250);
    }
  }
  function added() {
    // Sites with verified reply selectors use this guess only when they have matched nothing for a
    // long while, and never for text that could be part of the sent message.
    const strict = !!(site() || {}).strictSend;
    if (!seen || (strict && Date.now() - sentAt < 45000)) return "";
    const probe = bare(sentPrompt).slice(0, 60);
    const composer = findComposer();
    const own = ownMessage(probe, composer);
    const after = el => !own || (!own.contains(el) && !!(own.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING));
    const parts = [];
    const walk = parent => {
      for (const child of parent.children) {
        const text = squash(child.textContent);
        if (!text || child.matches(CHROME)) continue;
        if (seen.has(child) || (own && child.contains(own)) || (composer && child.contains(composer))) {
          walk(child);
          continue;
        }
        const reply = after(child) && visible(child) ? tidy(textWithoutChrome(child)) : "";
        // Paragraphs of a long prompt are not the reply.
        const letters = bare(reply);
        if (!reply || PLACEHOLDER.test(reply) ||
            (sentPrompt.length > 200 && letters.length > 40 && bare(sentPrompt).includes(letters)) ||
            (strict && letters.length > 40 && bare(sentPrompt).includes(letters.slice(0, 60))) ||
            (!own && probe && letters.includes(probe))) continue;
        parts.push(reply);
      }
    };
    walk(document.body);
    // Without the sent message to anchor on, only the last block is safe to take.
    return own ? parts.join("\n") : parts[parts.length - 1] || "";
  }
  // Tags and attributes only, never text: enough to write selectors for a site.
  function outline() {
    const rows = [];
    const walk = (el, depth) => {
      if (rows.length > 1500 || /^(SCRIPT|STYLE|SVG)$/i.test(el.tagName)) return;
      const attributes = ["role", "data-testid", "data-role", "data-message-author-role"]
        .map(name => el.getAttribute(name) ? ` ${name}=${el.getAttribute(name).slice(0, 40)}` : "").join("");
      const classes = typeof el.className === "string" ? el.className.split(/\s+/).filter(Boolean).slice(0, 3).join(".") : "";
      const own = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join("").length;
      rows.push("  ".repeat(Math.min(depth, 30)) + el.tagName.toLowerCase() + (classes ? "." + classes : "") +
        attributes + (own ? ` [${own} chars]` : "") + (seen && !seen.has(el) && squash(el.textContent) ? " NEW" : ""));
      for (const child of el.children) walk(child, depth + 1);
    };
    walk(document.body, 0);
    return rows.join("\n");
  }
  // Short text a site puts up around the chat (banners, toasts), where some announce a used-up limit.
  const notices = () => [...document.querySelectorAll(
    '[role="alert"], [role="status"], [aria-live="assertive"], [class*="toast" i], [class*="banner" i], [class*="limit" i]')]
    .filter(visible).map(el => (el.innerText || "").replace(/\s+/g, " ").trim())
    .filter(text => text && text.length < 300).slice(0, 8);
  function snapshot() {
    try {
      const current = site();
      if (!current) return { ok: false, error: "Unsupported chat site." };
      const composer = findComposer();
      const responses = responseNodes().map(nodeText).filter(text => text && !PLACEHOLDER.test(text));
      const url = location.href;
      return {
        ok: true,
        label: current.label,
        url,
        title: document.title || "",
        composer: !!composer,
        signedIn: !!composer && !loginPage(url) && !anyVisible(current.signedOut),
        signedOut: anyVisible(current.signedOut),
        challenge: challenged(),
        refused: refused(),
        loginPage: loginPage(url),
        stopping: isStopping(),
        responses,
        added: added(),
        notices: notices(),
      };
    } catch (error) {
      return { ok: false, error: error.message || String(error) };
    }
  }
  async function send(prompt, options = {}) {
    try {
      const current = site();
      if (!current) return { ok: false, error: "Unsupported chat site." };
      if (!findComposer()) {
        return { ok: false, error: `${current.label} chat is not signed in.` };
      }
      if (!options.keep) await startFresh();
      else await until(() => responseNodes().length, 15000, `${current.label} saved chat could not be reopened.`);
      if (options.model) await selectModel(options.model);
      await until(
        () => findComposer(),
        10000, `${current.label} chat did not open. Sign in through your browser and retry.`
      );
      await settle();
      const before = responseNodes().map(nodeText).filter(text => text && !PLACEHOLDER.test(text));
      remember(prompt);
      // Pages that are still loading can replace the chat box and drop the text,
      // so type until the page shows that it really took the message.
      const probe = bare(prompt).slice(0, 60);
      const holds = box => !!box && bare(box.tagName === "TEXTAREA" ? box.value : box.textContent).includes(probe);
      const holding = () => holds(findComposer()) ? findComposer() : null;
      const echoed = () => !holding() && bare(document.body.textContent).includes(probe);
      let typed = false;
      let taken = false;
      for (let attempt = 0; attempt < 4 && !taken; attempt++) {
        if (attempt && (signInPrompt() || challenged())) break;
        let composer = holding();
        if (!composer) {
          const box = findComposer();
          if (box) setText(box, prompt);
          await sleep(600);
          composer = holding();
          if (!composer) continue;
        }
        typed = true;
        // Some chat boxes keep only the first part of a long message without saying so.
        const kept = bare(composer.tagName === "TEXTAREA" ? composer.value : composer.textContent).length;
        if (kept < bare(prompt).length * 0.9) {
          const room = composer.tagName === "TEXTAREA" ? composer.value.length : composer.innerText.length;
          return { ok: false, error: `${current.label} accepts only about ${room} characters in one message, ` +
            `and this one has ${prompt.length}. Nothing was sent.` };
        }
        let button = null;
        try {
          // Give a labelled button time to appear before guessing by position.
          button = await until(() => findSend(composer, false), 2500, "no send button");
        } catch (error) {
          button = findSend(composer);
        }
        if (!holding()) continue;
        composer = holding();
        if (button) button.click();
        else pressEnter(composer);
        // Sent: the page shows the message or is answering, or the same box emptied.
        const left = () => echoed() || anyVisible(current.stop) || (composer.isConnected && !holds(composer));
        try {
          await until(left, 4000, "unsent");
          taken = true;
        } catch (error) {
          if (!holding()) continue;
          pressEnter(holding());
          try {
            await until(left, 4000, "unsent");
            taken = true;
          } catch (failed) {}
        }
      }
      if (!taken) {
        if (challenged()) return { ok: true, before };
        if (signInPrompt()) return { ok: false, error: `${current.label} chat is not signed in.` };
        return { ok: false, error: typed
          ? `${current.label} did not send the message typed into its chat box.`
          : `${current.label}'s chat box did not keep the message; nothing was sent.` };
      }
      return { ok: true, before };
    } catch (error) {
      return { ok: false, error: error.message || String(error), usageLimit: error.usageLimit === true };
    }
  }
  globalThis.__codelaboon = { snapshot, send, config, models, outline };
})();
