# RC67 makes FreeAI the preferred free provider

Free (Auto) tries FreeAI's `auto/coding:free` first when a token is configured. If FreeAI is unavailable or you have no token, Codelaboon uses the other available free providers.

Create a token under FreeAI Settings > API and save it in Connections, run `codelaboon configure freeai`, or set `FREEAI_API_KEY`. Codelaboon connects to the hosted API.
