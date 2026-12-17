# RC87: task model picker, prompt-budget guards, and clearer task logs

This RC follows RC86 with a CI test alignment for the larger task log tail.

Tasks model selection is engine-aware and includes OpenCode models. The task
models API accepts `?engine=...`, includes provider `model_names` entries, and
adds OpenCode CLI models (including `opencode/iceman-free`) when relevant. The
Tasks UI reloads models when the engine changes and shows model labels.

Task prompt construction is capped to reduce "context filled up / crash on start"
failures on small-context models. Notepad prompt injection is size-bounded,
conversation/reply prompt injection is reduced, and the final worker prompt is
capped (`CODELABOON_TASK_PROMPT_MAX_CHARS`, default 48000) in both the watch
supervisor and cloud worker.

Task logs are more useful: the logs API returns a larger tail (64 KiB) plus
attempt metadata (status/phase/stage/engine/failure/exit code) and available
extra logs, and the UI shows that metadata. The bounded/redacted log test was
updated to match the 64 KiB tail.

RC85 fixes remain in place (OpenCode DeepSeek browser chat / Connections smoke).
