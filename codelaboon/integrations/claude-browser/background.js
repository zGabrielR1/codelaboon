const api = globalThis.browser || globalThis.chrome;

async function handleMessage(message, sender) {
  if (!message || typeof message !== "object") return null;
  if (new URL(sender.url || "about:blank").origin !== "https://claude.ai" ||
      !["prompt", "reply"].includes(message.action) ||
      !/^[A-Za-z0-9_-]{43}$/.test(message.token)) return null;

  const sendReply = message.action === "reply";
  const response = await fetch("http://127.0.0.1:18767/" + message.action, {
    method: sendReply ? "POST" : "GET",
    headers: {
      Authorization: "Bearer " + message.token,
      "Content-Type": "application/json",
    },
    body: sendReply ? JSON.stringify(message.result) : undefined,
  });
  if (!response.ok) throw new Error("Codelaboon bridge rejected the request.");
  const data = await response.json();
  const tab = sender.tab;
  if (!tab) return data;
  if (!sendReply && data.background && tab.active) {
    const tabs = await api.tabs.query({ windowId: tab.windowId });
    const previous = tabs.filter(candidate => candidate.id !== tab.id)
      .sort((first, second) => (second.lastAccessed || 0) - (first.lastAccessed || 0))[0];
    if (previous) {
      await api.tabs.update(previous.id, { active: true }).catch(() => {});
    }
  }
  if (sendReply && message.background && message.result.reply) {
    setTimeout(() => api.tabs.remove(tab.id).catch(() => {}), 250);
  }
  return data;
}

api.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || typeof message !== "object") return false;
  handleMessage(message, sender).then(
    data => sendResponse(data),
    error => sendResponse({ __codelaboonBridgeError: error?.message || String(error) })
  );
  return true;
});
