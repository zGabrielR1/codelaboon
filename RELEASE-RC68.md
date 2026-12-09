# RC68 shows the model that answered Free (Auto) messages

Free (Auto) remains the default. Browser chat, the built-in TUI, and CLI chat show the model FreeAI reports for each answer. If FreeAI returns only its routing alias, Codelaboon shows that alias. Other free providers show their selected route. The native Chat Completions gateway preserves the upstream response model and includes the chosen route in the X-Codelaboon-Route response header.
