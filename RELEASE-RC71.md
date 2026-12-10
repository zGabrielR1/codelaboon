# RC71 fixes engine streaming, adds web projects/settings, and Kimi/DeepSeek/GLM browser free lanes

Default-engine replies now stream correctly: the gateway serves HTTP/1.1 chunked SSE, synthesizes missing finish chunks, and translates JSON-only upstream replies into SSE for streaming clients. Detected free models are selectable in the engine and web pickers before verification.

The web workspace gains project folders on conversations and tasks (with Open-folder actions and full-permissions task creation) and a Settings dialog for routing, model checks, metrics, permissions defaults, update checks, and the default project folder.

Kimi, DeepSeek, and GLM (Z.ai) can now join Free (Auto) through their signed-in Firefox chat sessions, like Claude.ai browser chat — run `codelaboon kimi-browser setup` (or `deepseek-browser` / `glm-browser`), load the add-on, and test the connection. Live site automation for the new sites is best-effort.
