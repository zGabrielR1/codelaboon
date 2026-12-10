# RC70 adds multiple OpenAI-compatible endpoints and true text streaming

Configure any number of compatible base URLs, each with its own key — for example `codelaboon compatible add Kitani --base-url https://api.kitani.ai/v1 --free` — and use their models as `kitani/<model>` in chat and in the default engine. `codelaboon compatible check` reports whether each base URL still answers, which models it offers, and which are explicitly free; `compatible sources` suggests signup endpoints to add.

Default-engine replies now stream text as tokens arrive instead of appearing all at once when the upstream reply finishes.
