const ORIGINS = new Set([
  "https://claude.ai",
  "https://www.kimi.com",
  "https://kimi.com",
  "https://chat.deepseek.com",
  "https://chat.z.ai",
]);

async function relay(action, token, result) {
  const sendReply = action === "reply";
  let lastError;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const response = await fetch("http://127.0.0.1:18767/" + action, {
        method: sendReply ? "POST" : "GET",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: sendReply ? JSON.stringify(result || {}) : undefined,
      });
      if (!response.ok) throw new Error("Codelaboon bridge rejected the request.");
      return await response.json();
    } catch (error) {
      lastError = error;
      if (attempt === 0) await new Promise(resolve => setTimeout(resolve, 250));
    }
  }
  throw lastError;
}

browser.runtime.onMessage.addListener(async (message, sender) => {
  if (!message || typeof message !== "object") return;
  if (!ORIGINS.has(new URL(sender.url || "about:blank").origin) ||
      !["prompt", "reply"].includes(message.action) ||
      !/^[A-Za-z0-9_-]{43}$/.test(message.token)) return;

  const sendReply = message.action === "reply";
  const data = await relay(message.action, message.token, message.result);
  const tab = sender.tab;
  if (!tab) return data;
  if (!sendReply && data.background && tab.active) {
    const tabs = await browser.tabs.query({ windowId: tab.windowId });
    const previous = tabs.filter(candidate => candidate.id !== tab.id)
      .sort((first, second) => second.lastAccessed - first.lastAccessed)[0];
    if (previous) {
      await browser.tabs.update(previous.id, { active: true }).catch(() => {});
    }
  }
  if (sendReply && message.background && message.result?.reply) {
    setTimeout(() => browser.tabs.remove(tab.id).catch(() => {}), 250);
  }
  return data;
});
