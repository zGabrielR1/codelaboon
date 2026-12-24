(async () => {
  const api = globalThis.browser || globalThis.chrome;
  const match = /^#codelaboon=([A-Za-z0-9_-]{43})$/.exec(location.hash);
  if (!match) return;
  const token = match[1];
  history.replaceState(null, "", location.pathname + location.search);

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
      stop: ['button[aria-label*="stop" i]', 'button[data-testid*="stop" i]'],
      fresh: true,
    },
    "www.kimi.com": KIMI,
    "kimi.com": KIMI,
    "chatgpt.com": {
      label: "ChatGPT",
      composer: ["#prompt-textarea", '[contenteditable="true"][role="textbox"]'],
      send: ['button[data-testid="send-button"]:not(:disabled)'],
      response: ['[data-message-author-role="assistant"]'],
      stop: ['button[data-testid="stop-button"]'],
      freshSelectors: ['[data-testid="create-new-chat-button"]'],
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
  const site = SITES[location.hostname];
  if (!site) return;

  async function until(predicate, timeout, error) {
    const end = Date.now() + timeout;
    while (Date.now() < end) {
      const value = predicate();
      if (value) return value;
      await new Promise(resolve => setTimeout(resolve, 200));
    }
    throw new Error(error);
  }
  const visible = el => {
    if (!el || el.disabled) return false;
    if (el.getAttribute && el.getAttribute("aria-disabled") === "true") return false;
    return el.getClientRects().length > 0;
  };
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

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

  function genericComposer() {
    const areas = [...document.querySelectorAll(
      'textarea:not([readonly]), [contenteditable="true"]')]
      .filter(el => visible(el) && (el.tagName === "TEXTAREA" || el.getAttribute("role") === "textbox" || el.isContentEditable));
    return areas[areas.length - 1] || null;
  }

  function findComposer() {
    const specific = site.composer ? pick(site.composer) : null;
    return specific || genericComposer();
  }

  function nodeText(node) {
    const exclude = site.excludeResponse || [];
    if (!exclude.length || !exclude.some(selector => {
      try { return !!node.querySelector(selector); } catch (error) { return false; }
    })) {
      return (node.innerText || "").trim();
    }
    const clone = node.cloneNode(true);
    for (const selector of exclude) {
      try {
        clone.querySelectorAll(selector).forEach(child => child.remove());
      } catch (error) {
        // Ignore an invalid exclusion selector.
      }
    }
    return (clone.textContent || "").trim();
  }

  function collectResponseNodes(selectors) {
    let nodes;
    try {
      nodes = [...document.querySelectorAll(selectors.join(", "))];
    } catch (error) {
      return [];
    }
    const exclude = site.excludeResponse || [];
    nodes = nodes.filter(el => visible(el) && (el.innerText || "").trim() &&
      !exclude.some(selector => {
        try { return !!el.closest(selector); } catch (error) { return false; }
      }));
    return nodes.filter(node => !nodes.some(other => other !== node && other.contains(node)));
  }

  function responseNodes() {
    const specific = site.response ? collectResponseNodes(site.response) : [];
    return specific.length ? specific : collectResponseNodes(GENERIC_RESPONSE);
  }

  function isStopping() {
    for (const selector of (site.stop || []).concat(GENERIC_STOP)) {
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

  function findSend(composer) {
    let container = composer;
    for (let depth = 0; depth < 7 && container; depth++) {
      container = container.parentElement;
      if (!container) break;
      const specific = site.send ? pick(site.send, container) : null;
      if (specific) return specific;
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
        return /send|发送|發送|submit/i.test(label) || el.type === "submit";
      });
      if (labelled) return labelled;
      if (buttons.length && depth >= 2) return buttons[buttons.length - 1];
    }
    const global = site.send ? pick(site.send) : null;
    return global || null;
  }

  function setText(composer, prompt) {
    composer.focus();
    if (composer.tagName === "TEXTAREA") {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
      setter.call(composer, prompt);
      composer.dispatchEvent(new InputEvent("input", { bubbles: true, data: prompt, inputType: "insertText" }));
      composer.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }
    document.execCommand("selectAll", false, null);
    if (!document.execCommand("insertText", false, prompt)) {
      composer.textContent = prompt;
      composer.dispatchEvent(new InputEvent("input", { bubbles: true, data: prompt, inputType: "insertText" }));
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
    if (site.fresh) {
      if (responseNodes().length) throw new Error(`${site.label} did not open a new conversation.`);
      return;
    }
    const existing = site.freshPath && site.freshPath.test(location.pathname);
    let fresh = pick(site.freshSelectors || []);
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
    if (fresh && (existing || responseNodes().length)) {
      fresh.click();
      await sleep(1200);
      await until(
        () => !responseNodes().length,
        6000, `${site.label} did not open a new conversation.`
      );
    }
  }

  let result;
  let background = false;
  try {
    const request = await api.runtime.sendMessage({ action: "prompt", token });
    if (request && request.__codelaboonBridgeError) throw new Error(request.__codelaboonBridgeError);
    const { prompt } = request;
    background = request.background === true;
    await until(
      () => findComposer(),
      15000, `${site.label} chat did not open. Sign in through your usual browser tab and retry.`
    );
    await startFresh();
    const composer = await until(
      () => findComposer(),
      10000, `${site.label} chat did not open. Sign in through your usual browser tab and retry.`
    );
    const before = new Set(responseNodes().map(nodeText));
    setText(composer, prompt);
    await sleep(300);
    const send = await until(
      () => findSend(composer),
      10000, `${site.label}'s send button was unavailable.`
    ).catch(() => null);
    if (send) send.click();
    else pressEnter(composer);

    let previousText = "";
    let stableSince = Date.now();
    const reply = await until(() => {
      const nodes = responseNodes();
      const last = nodes[nodes.length - 1];
      const text = last ? nodeText(last) : "";
      if (!text || before.has(text)) {
        stableSince = Date.now();
        return "";
      }
      if (text !== previousText) {
        previousText = text;
        stableSince = Date.now();
      }
      if (isStopping()) {
        stableSince = Date.now();
        return "";
      }
      return Date.now() - stableSince >= 3000 ? text : "";
    }, 175000, `${site.label} did not return readable reply text. Check its browser tab for the response or a usage limit.`);
    result = { reply };
  } catch (error) {
    result = { error: error.message };
  }
  const acknowledgement = await api.runtime.sendMessage({ action: "reply", token, result, background });
  if (acknowledgement && acknowledgement.__codelaboonBridgeError) throw new Error(acknowledgement.__codelaboonBridgeError);
})().catch(error => console.error("Codelaboon browser bridge:", error.message));
