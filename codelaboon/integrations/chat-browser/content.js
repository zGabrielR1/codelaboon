(async () => {
  const match = /^#codelaboon=([A-Za-z0-9_-]{43})$/.exec(location.hash);
  if (!match) return;
  const token = match[1];
  history.replaceState(null, "", location.pathname + location.search);

  const SITES = {
    "claude.ai": {
      label: "Claude.ai",
      composer: ['.tiptap[contenteditable="true"]', '[contenteditable="true"][role="textbox"]'],
      send: ['button[aria-label="Send message"]:not(:disabled)', 'button[data-testid="send-button"]:not(:disabled)'],
      response: [".font-claude-response", '[data-testid="assistant-message"]'],
      stop: ['button[aria-label*="stop" i]', 'button[data-testid*="stop" i]'],
      fresh: true,
    },
    "www.kimi.com": { label: "Kimi" },
    "kimi.com": { label: "Kimi" },
    "chat.deepseek.com": { label: "DeepSeek" },
    "chat.z.ai": { label: "GLM (Z.ai)" },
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
  const visible = el => !!el && el.getClientRects().length > 0 && !el.disabled;
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

  function pick(selectors) {
    for (const selector of selectors) {
      const found = [...document.querySelectorAll(selector)].filter(visible);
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
    if (site.composer) return pick(site.composer);
    return genericComposer();
  }

  function responseNodes() {
    const selectors = site.response || [
      '[data-role="assistant"]', '[data-testid*="assistant"]', '[data-testid*="response"]',
      'main [class*="message"]', 'main [class*="response"]', "main article",
    ];
    const nodes = [...document.querySelectorAll(selectors.join(", "))]
      .filter(el => visible(el) && (el.innerText || "").trim());
    return nodes.filter(node => !nodes.some(other => other !== node && other.contains(node)));
  }

  function isStopping() {
    const selectors = site.stop || ['button[aria-label*="stop" i]', 'button[aria-label*="停止"]', '[role="button"][aria-label*="stop" i]'];
    return [...document.querySelectorAll(selectors.join(", "))].some(visible);
  }

  function findSend(composer) {
    if (site.send) {
      const found = pick(site.send);
      if (found) return found;
    }
    let container = composer;
    for (let depth = 0; depth < 6 && container; depth++) {
      container = container.parentElement;
      if (!container) break;
      const buttons = [...container.querySelectorAll('button:not(:disabled), [role="button"]')]
        .filter(el => visible(el) && !/attach|upload|voice|microphone|mic|附件|语音/i.test(el.getAttribute("aria-label") || ""));
      const labelled = buttons.find(el => /send|发送|發送|submit/i.test(el.getAttribute("aria-label") || el.textContent || ""));
      if (labelled) return labelled;
      if (buttons.length && depth >= 2) return buttons[buttons.length - 1];
    }
    return null;
  }

  function setText(composer, prompt) {
    composer.focus();
    if (composer.tagName === "TEXTAREA") {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
      setter.call(composer, prompt);
      composer.dispatchEvent(new InputEvent("input", { bubbles: true, data: prompt, inputType: "insertText" }));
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
        key: "Enter", code: "Enter", bubbles: true, cancelable: true,
      }));
    }
  }

  async function startFresh() {
    if (site.fresh) {
      if (responseNodes().length) throw new Error(`${site.label} did not open a new conversation.`);
      return;
    }
    const fresh = [...document.querySelectorAll('button, a, [role="button"]')]
      .find(el => visible(el) && /new chat|新对话|新對話|开启新对话|開啟新對話/i.test(el.getAttribute("aria-label") || el.textContent || ""));
    if (fresh) {
      fresh.click();
      await sleep(1200);
    }
  }

  let result;
  let background = false;
  try {
    const request = await browser.runtime.sendMessage({ action: "prompt", token });
    const { prompt } = request;
    background = request.background === true;
    const composer = await until(
      () => findComposer(),
      15000, `${site.label} chat did not open. Sign in through your usual browser tab and retry.`
    );
    await startFresh();
    const before = new Set(responseNodes().map(node => (node.innerText || "").trim()));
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
      const text = (last?.innerText || "").trim();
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
      return Date.now() - stableSince >= 2500 ? text : "";
    }, 175000, `${site.label} did not return readable reply text. Check its browser tab for the response or a usage limit.`);
    result = { reply };
  } catch (error) {
    result = { error: error.message };
  }
  await browser.runtime.sendMessage({ action: "reply", token, result, background });
})().catch(error => console.error("Codelaboon browser bridge:", error.message));
