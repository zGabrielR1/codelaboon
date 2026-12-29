"""Loopback wire transport for the source-forked coding-agent runtimes.

Unlike provider.chat(), this preserves tool calls, tool results and SSE.
Credentials remain in Python; each launch gets a private loopback token.
"""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import secrets
import select
import socket
import tempfile
import sys
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

import requests

from codelaboon import free_auto
from codelaboon.paths import config_dir
from codelaboon.streaming import stream_bytes

COMPATIBLE = {"ourfree", "kilo", "pollinations", "openrouter", "nvidia", "luna", "chatgpt",
              "local", "openrouter_free", "freeai", "mistral_labs", "groq", "cerebras", "wusrouter", "howtofix", "copilot", "claude", "claude_browser", "chatgpt_browser", "muse", "gemini_browser", "grok_browser", "kimi", "deepseek", "glm", "gemini", "freebuff", "zai_free", "vercel", "vercel_free"}
FREE_COMPATIBLE = {"freeai", "mistral_labs", "ourfree", "kilo", "pollinations", "openrouter_free", "freebuff", "zai_free", "vercel_free", "kimi", "deepseek", "glm"}


# The connection of the engine that the current thread is answering.
requester = threading.local()


def hung_up():
    """Whether the engine has closed that connection, so nobody would read the reply."""
    connection = getattr(requester, "connection", None)
    if connection is None:
        return False
    try:
        return bool(select.select([connection], [], [], 0)[0]) and not connection.recv(1, socket.MSG_PEEK)
    except ConnectionError:
        return True
    except (OSError, ValueError):
        return False


def is_compatible(name, provider):
    """Built-in wire providers plus any configured compatible endpoint."""
    return (name in COMPATIBLE or getattr(provider, "compatible_endpoint", False) is True
            or getattr(provider, "browser_chat", False) is True)


def is_free_lane(name, provider):
    """Built-in free lanes plus operator-asserted free compatible endpoints."""
    return name in FREE_COMPATIBLE or getattr(provider, "free_lane", False) is True


def _any_free_lane(providers):
    return any(is_free_lane(name, provider) for name, provider in providers.items())


from codelaboon.context_window import too_long


class FreeRoutingUnavailable(ValueError):
    def __init__(self,message,retry_after=60):
        super().__init__(message);self.retry_after=max(1,min(int(retry_after),3600))


def retry_delay(response,default=60):
    value=response.headers.get('Retry-After','')
    try:return max(1,min(int(value),3600))
    except (ValueError,TypeError):
        try:
            from email.utils import parsedate_to_datetime
            return max(1,min(int(parsedate_to_datetime(value).timestamp()-time.time()),3600))
        except (ValueError,TypeError,OverflowError):return default


def _sse_frame(payload):
    return ("data: " + json.dumps(payload) + "\n\n").encode()


def normalize_chat_stream(chunks, model=""):
    """Yield chat-completion bytes in the SSE shape streaming SDKs require.

    Some compatible upstreams end their SSE stream with ``[DONE]`` (or EOF)
    without ever sending a ``finish_reason`` chunk, or ignore ``stream``
    and answer with one JSON document.  The AI SDK's OpenAI-compatible
    parser treats the first as a fatal truncated stream and the second as
    unparsable, so pass real frames through unchanged but synthesize the
    missing finish chunk / ``[DONE]``, and translate a JSON completion
    into equivalent SSE chunks when the client asked for a stream.
    """
    pending = bytearray()
    mode = None
    started = finished = saw_tool = error_seen = done_sent = False
    last_id = None
    last_model = model
    last_usage = None
    created = int(time.time())
    json_buffer = bytearray()

    def finish_payload():
        payload = {"id": last_id or ("chatcmpl-" + secrets.token_hex(12)),
                   "object": "chat.completion.chunk", "created": created,
                   "model": last_model or model,
                   "choices": [{"index": 0, "delta": {},
                                "finish_reason": "tool_calls" if saw_tool else "stop"}]}
        if last_usage:
            payload["usage"] = last_usage
        return payload

    def json_frames(raw):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("choices"), list) or not data["choices"]:
            return None
        choice = data["choices"][0] if isinstance(data["choices"][0], dict) else {}
        message = choice.get("message")
        if not isinstance(message, dict):
            message = {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content
                               if isinstance(part, dict) and part.get("type") in ("text", "output_text"))
        base = {"id": data.get("id") or ("chatcmpl-" + secrets.token_hex(12)),
                "object": "chat.completion.chunk",
                "created": data.get("created") or created,
                "model": data.get("model") or model}
        delta = {"role": "assistant"}
        if isinstance(content, str) and content:
            delta["content"] = content
        calls = []
        if isinstance(message.get("tool_calls"), list):
            for index, call in enumerate(message["tool_calls"]):
                if isinstance(call, dict):
                    call = dict(call)
                    call.setdefault("index", index)
                    calls.append(call)
        if calls:
            delta["tool_calls"] = calls
        frames = [_sse_frame({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]})]
        final = {**base, "choices": [{"index": 0, "delta": {},
                                      "finish_reason": choice.get("finish_reason") or ("tool_calls" if calls else "stop")}]}
        if isinstance(data.get("usage"), dict):
            final["usage"] = data["usage"]
        frames.append(_sse_frame(final))
        frames.append(b"data: [DONE]\n\n")
        return frames

    for chunk in chunks:
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        if not chunk:
            continue
        if mode == "json":
            json_buffer.extend(chunk)
            continue
        pending.extend(chunk)
        if mode is None:
            stripped = bytes(pending).lstrip()
            if not stripped:
                continue
            mode = "json" if stripped[:1] in (b"{", b"[") else "sse"
            if mode == "json":
                json_buffer.extend(pending)
                pending.clear()
                continue
        out = bytearray()
        while True:
            index = pending.find(b"\n")
            if index < 0:
                break
            line = bytes(pending[:index])
            del pending[:index + 1]
            is_done = line.startswith(b"data:") and line[5:].strip() == b"[DONE]"
            if is_done and started and not finished and not error_seen:
                out += _sse_frame(finish_payload())
                finished = True
            out += line + b"\n"
            if is_done:
                done_sent = True
                continue
            if not line.startswith(b"data:"):
                continue
            try:
                value = json.loads(line[5:].strip())
            except (ValueError, TypeError):
                continue
            if not isinstance(value, dict):
                continue
            started = True
            if isinstance(value.get("id"), str):
                last_id = value["id"]
            if isinstance(value.get("model"), str):
                last_model = value["model"]
            if isinstance(value.get("usage"), dict):
                last_usage = value["usage"]
            if value.get("error"):
                error_seen = True
            for choice in value.get("choices") or []:
                if not isinstance(choice, dict):
                    continue
                if choice.get("finish_reason"):
                    finished = True
                delta = choice.get("delta")
                if isinstance(delta, dict) and (delta.get("tool_calls") or delta.get("function_call")):
                    saw_tool = True
        if out:
            yield bytes(out)
    if mode == "json":
        frames = json_frames(bytes(json_buffer)) if json_buffer else None
        if frames:
            yield from frames
        elif json_buffer:
            yield bytes(json_buffer)
        return
    if pending:
        yield bytes(pending)
    if started and not finished and not error_seen and not done_sent:
        yield _sse_frame(finish_payload())
        yield b"data: [DONE]\n\n"


def early_stream_error(response):
    """Inspect an SSE prelude before committing a free route to the client."""
    content_type=response.headers.get('Content-Type','')
    if not isinstance(content_type,str):return ''
    if 'application/json' in content_type:
        try:value=response.json()
        except (ValueError,requests.RequestException):return ''
        return str(value.get('error','')) if isinstance(value,dict) else ''
    if 'text/event-stream' not in content_type:return ''
    # Snapshot how to read the body *before* consuming any of it, then peek
    # line by line as bytes arrive instead of waiting for a full buffer.
    source=stream_bytes(response);buffer=[];pending=b'';size=0
    error='';committed=False
    try:
        for chunk in source:
            buffer.append(chunk);pending+=chunk;size+=len(chunk)
            while b'\n' in pending:
                line,pending=pending.split(b'\n',1)
                if not line.startswith(b'data:'):continue
                data=line[5:].strip()
                if data==b'[DONE]':committed=True;break
                try:value=json.loads(data)
                except (ValueError,UnicodeError):continue
                if not isinstance(value,dict):continue
                if value.get('error'):error=str(value['error']);break
                choices=value.get('choices',[])
                if not isinstance(choices,list):continue
                for choice in choices:
                    delta=choice.get('delta',{})
                    if delta.get('content') or delta.get('tool_calls') or choice.get('finish_reason'):committed=True
            if error or committed or size>=65536:break
    finally:
        def replay(*args,**kwargs):
            yield from buffer
            yield from source
        response.iter_content=replay
    return error


class Gateway:
    def __init__(self, providers, health_checks=True, task_class=None):
        self.providers = providers
        self.task_class=task_class
        self.health_checks = health_checks
        self.health_started = set()
        self.token = secrets.token_urlsafe(32)
        self.cooldowns = {}
        self.catalog = None
        self.local = requests.Session()
        self.local.trust_env = False
        self.closed = threading.Event()
        self.discovery_errors = {}
        self.reload_providers=None
        self.connection_revision=None
        self.provider_generation=0
        self.reload_lock=threading.Lock()
        self.model_alias = None
        prompt_path=os.environ.get('CODELABOON_TASK_SYSTEM_PROMPT_FILE')
        self.task_system_prompt=Path(prompt_path).read_text(encoding='utf-8')[:20000] if prompt_path else ''
        self.task_model=os.environ.get('CODELABOON_TASK_MODEL') if os.environ.get('CODELABOON_HEADLESS_TASK')=='1' else None

    def refresh_connections(self):
        if self.reload_providers is None:return
        from codelaboon.connections import revision
        current=revision()
        if current==self.connection_revision:return
        with self.reload_lock:
            if current==self.connection_revision:return
            self.providers=self.reload_providers()
            self.provider_generation+=1
            self.catalog=None;self.cooldowns.clear();self.health_started.clear()
            self.connection_revision=current

    def health_applies(self,name,provider):
        from providers.base import BaseProvider
        from codelaboon import model_health
        return (self.health_checks and model_health.enabled() and isinstance(provider,BaseProvider)
                and getattr(provider, "browser_chat", False) is not True
                and model_health.eligible(name,provider))

    def visible(self,rows):
        from codelaboon import model_health
        result=[];unverified=[]
        for row in rows:
            name,_,model=row['id'].partition('/')
            provider=self.providers.get(name)
            if provider and self.health_applies(name,provider):
                live=model_health.catalog(name,provider)
                if live is not None and model not in live:
                    continue
                if not model_health.verified(name,provider,model,coding=name in model_health.WIRE_PROVIDERS):
                    # Detected by the free catalogue but not yet verified:
                    # keep it selectable (after verified rows, annotated)
                    # so users can pin a specific free model themselves.
                    unverified.append(dict(row, name=(row.get('name') or model)+' (free · unverified)'))
                    continue
            if provider and getattr(provider, "browser_chat", False) is True and model in getattr(provider, "model_names", {}):
                row = dict(row, name=provider.model_names[model],
                           description=provider.model_descriptions[model])
            result.append(row)
        result.extend(unverified)
        if os.environ.get('CODELABOON_HEADLESS_TASK')!='1' and set(self.providers)!={'local'}:
            from codelaboon.task_chat import model_rows
            result.extend(model_rows())
        return result

    def schedule_checks(self,name,provider,models=None):
        if not self.health_applies(name,provider) or name in self.health_started:
            return
        self.health_started.add(name)
        generation=self.provider_generation
        def verify():
            from codelaboon.model_health import check_provider,discover
            try:
                current=models;refresh=time.monotonic()+300;first=True
                while not self.closed.is_set() and generation==self.provider_generation:
                    if current is None or time.monotonic()>=refresh:
                        current=discover(name,provider);refresh=time.monotonic()+300
                    check_provider(name,provider,closed=self.closed,models=current,limit=2 if first else 1)
                    first=False
                    if self.closed.wait(60):
                        break
            except Exception:
                self.discovery_errors[name]='health_check_failed'
        threading.Thread(target=verify,daemon=True,name='free-model-check-'+name).start()

    def models(self, startup=False):
        self.refresh_connections()
        if self.catalog is not None:
            return self.visible(self.catalog)
        if startup:
            return self.start_catalogue()
        rows = ([{"id": "free", "name": "free (Auto)", "api": "chat"}]
                if _any_free_lane(self.providers) else [])
        for name, provider in self.providers.items():
            if not is_compatible(name, provider):
                continue
            if not provider.validate_api_key():
                continue
            try:
                from codelaboon import model_health
                models = model_health.discover(name,provider) if self.health_applies(name,provider) else provider.list_models()
                self.schedule_checks(name,provider,models)
                subscription = name == "chatgpt" and provider._credential()[1]
            except Exception:
                continue
            labels = getattr(provider, "model_names", {})
            from codelaboon.context_window import known
            rows.extend({**known(provider, model), "id": f"{name}/{model}", "name": labels.get(model, model),
                         "api": {"claude": "anthropic", "gemini": "google"}.get(name,
                             "responses" if subscription else "chat")} for model in models)
        self.catalog = rows
        return self.visible(rows)

    def start_catalogue(self, budget=1.0):
        """Render promptly, even when provider discovery/auth endpoints stall."""
        cache = config_dir() / "native-models.json"
        try:
            saved = json.loads(cache.read_text(encoding="utf-8")) if cache.stat().st_size < 2_000_000 else {}
        except (OSError, ValueError):
            saved = {}
        entries = {}
        pending = queue.Queue()
        lock = threading.Lock()
        complete = threading.Event()
        free = [{"id": "free", "name": "free (Auto)", "api": "chat"}] if _any_free_lane(self.providers) else []
        def key(name, provider):
            return name + ":" + getattr(provider, "base_url", "")
        for name, provider in self.providers.items():
            if not is_compatible(name, provider) or not provider.validate_api_key():
                continue
            api = {"claude": "anthropic", "gemini": "google"}.get(name, "chat")
            if name == "chatgpt" and not (provider.api_key.strip() or os.environ.get("OPENAI_API_KEY")):
                api = "responses"
            cached = saved.get(key(name, provider), []) if isinstance(saved, dict) else []
            valid = [row for row in cached if isinstance(row, dict) and
                     isinstance(row.get("id"), str) and row["id"].startswith(name + "/") and
                     isinstance(row.get("name"), str) and row.get("api") == api] if isinstance(cached, list) else []
            roster = getattr(provider, "models", None) or getattr(provider, "default_models", [])
            entries[name] = valid or [{"id": name + "/" + model, "name": model, "api": api}
                                      for model in roster if isinstance(model, str)]
            pending.put((name, provider, api))
        def snapshot():
            return free + [row for rows in entries.values() for row in rows]
        self.catalog = snapshot()
        remaining = pending.qsize()
        if not remaining:
            return self.visible(self.catalog)
        generation=self.provider_generation
        def worker():
            nonlocal remaining
            while not self.closed.is_set():
                try:
                    name, provider, api = pending.get_nowait()
                except queue.Empty:
                    return
                try:
                    from codelaboon import model_health
                    models = model_health.discover(name,provider) if self.health_applies(name,provider) else provider.list_models()
                    self.schedule_checks(name,provider,models)
                    labels = getattr(provider, "model_names", {})
                    from codelaboon.context_window import known
                    rows = [{**known(provider, model), "id": name + "/" + model, "name": labels.get(model, model), "api": api}
                            for model in models if isinstance(model, str)]
                    with lock:
                        if generation!=self.provider_generation:return
                        entries[name] = rows
                        self.catalog = snapshot()
                        if not self.closed.is_set():
                            saved_key = {key(n, self.providers[n]): value for n, value in entries.items()}
                            cache.parent.mkdir(parents=True, exist_ok=True)
                            descriptor, temporary = tempfile.mkstemp(prefix=".models-", dir=cache.parent)
                            try:
                                with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                                    json.dump(saved_key, stream)
                                os.replace(temporary, cache)
                            finally:
                                Path(temporary).unlink(missing_ok=True)
                except Exception as error:
                    self.discovery_errors[name] = type(error).__name__
                finally:
                    with lock:
                        remaining -= 1
                        if remaining == 0:
                            complete.set()
        for _ in range(min(4, remaining)):
            threading.Thread(target=worker, daemon=True, name="model-discovery").start()
        complete.wait(budget)
        return self.visible(list(self.catalog))

    def routes(self, model, task=None):
        if model == "free":
            entries = free_auto.ranked({key: value for key, value in self.providers.items()
                                        if is_free_lane(key, value)},task=task)
            from codelaboon import model_health
            def tier(rows):
                names=list(dict.fromkeys(entry.provider for entry in rows))
                queues={name:[entry.model for entry in rows if entry.provider==name and
                              not model_health.blocked(name,self.providers[name],entry.model,coding=True)] for name in names}
                return [(name,models[index]) for index in range(max([len(items) for items in queues.values()]+[0]))
                        for name,models in queues.items() if index<len(models) and self.cooldowns.get(name,0)<=time.monotonic()]
            preferred = [entry for entry in entries if entry.provider == "freeai"]
            entries = [entry for entry in entries if entry.provider != "freeai"]
            verified=[entry for entry in entries if model_health.verified(entry.provider,self.providers[entry.provider],entry.model,coding=True)]
            unknown=[entry for entry in entries if entry not in verified]
            from codelaboon import limits
            ordered=tier(preferred)+tier(verified)+tier(unknown)
            # Leave nearly spent models aside, unless nothing else is left.
            fresh=[route for route in ordered if not limits.until(f'{route[0]}/{route[1]}')]
            return (fresh or ordered)[:12]
        name, separator, identifier = model.partition("/")
        if not separator or name not in self.providers or not is_compatible(name, self.providers[name]):
            raise ValueError("Unknown codelaboon model")
        if not self.providers[name].validate_api_key():
            if getattr(self.providers[name], "browser_chat", False) is True:
                site = name.removesuffix("_browser")
                raise ValueError(f"Run codelaboon {site}-browser setup to enable this model.")
            raise ValueError(f"Configure {name} with codelaboon configure {name}")
        accepts = getattr(self.providers[name], "accepts", None)
        if accepts and not accepts({"id": identifier}):
            raise ValueError("This provider does not allow that model")
        return [(name, identifier)]

    def request(self, body, api, timeout=(15,180)):
        self.refresh_connections()
        model=body.get('model','')
        if self.model_alias and api=='anthropic' and (model in ('default','sonnet','opus','haiku') or model.startswith('claude-')):
            body=dict(body,model=self.model_alias)
        if self.task_model:body=dict(body,model=self.task_model.removeprefix('codelaboon/'))
        if api == "anthropic" and not body.get("model", "").startswith(("claude/","vercel/","vercel_free/")):
            from codelaboon.anthropic_bridge import MessagesResponse, to_chat
            routed = dict(body, model=body["model"].removesuffix("[1m]"))
            return MessagesResponse(self.request(to_chat(routed), "chat"), body["model"], bool(body.get("stream")))
        if api == "responses" and not body.get("model", "").startswith(("chatgpt/","vercel/","vercel_free/")):
            from codelaboon.responses_bridge import ResponsesResponse, to_chat
            return ResponsesResponse(self.request(to_chat(body), "chat", timeout=timeout), body)
        if api=='chat' and body.get('model','').startswith('task/'):
            if os.environ.get('CODELABOON_HEADLESS_TASK')=='1':raise ValueError('Workers cannot recursively route to task conversations')
            if set(self.providers)=={'local'}:raise ValueError('Open task conversations in a regular engine session; this gateway permits local inference only')
            from codelaboon.task_chat import TaskResponse
            return TaskResponse(body['model'][5:],body)
        if self.task_system_prompt:
            body=dict(body)
            if api=='chat':body['messages']=[{'role':'system','content':self.task_system_prompt},*body.get('messages',[])]
            elif api=='responses':body['instructions']=str(body.get('instructions') or '')+'\n\n'+self.task_system_prompt
            elif api=='anthropic':
                original=body.get('system') or []
                if isinstance(original,str):original=[{'type':'text','text':original}]
                body['system']=[*original,{'type':'text','text':self.task_system_prompt}]
            elif api=='google':
                original=body.get('systemInstruction') or {}
                body['systemInstruction']={**original,'parts':[*original.get('parts',[]),{'text':self.task_system_prompt}]}
        from codelaboon import routing_metrics
        category=routing_metrics.task_class(body.get('messages',[]),self.task_class)
        routes = self.routes(body.get("model", ""),task=category)
        if not routes:
            raise FreeRoutingUnavailable("No free coding model is currently ready. Configured free providers may be cooling down or unavailable; no paid fallback was used.")
        failures = []
        overflowed = False
        for name, model in routes:
            if body.get("model")=="free" and self.cooldowns.get(name,0)>time.monotonic():
                continue
            provider = self.providers[name]
            if body.get("model") != "free" and os.environ.get("CODELABOON_HEADLESS_TASK") == "1":
                from codelaboon import limits
                resting = int(limits.until(f"{name}/{model}") - time.time())
                if resting > 120:
                    # Already known to be spent: do not knock on the provider again.
                    raise ValueError(f"Rate limit reached for {name}/{model}; it resets in {resting} seconds.")
            if getattr(provider, "browser_chat", False) is True:
                if api != "chat":
                    raise ValueError("Browser chat requires Chat Completions, Messages, or Responses.")
                from providers import browser_headless
                browser_headless.last.hung_up = hung_up
                try:
                    return provider.engine_response(model, body)
                except ValueError as error:
                    if getattr(error, "usage_limit", False):
                        # The site gives no reset time; try again in an hour.
                        from codelaboon import limits
                        limits.spent(f"{name}/{model}", 3600)
                    raise
            if body.get('model') == 'free' and name in ('openrouter_free', 'mistral_labs'):
                accepts = getattr(provider, 'accepts', None)
                if not accepts or not accepts({'id': model}):
                    continue
            payload = dict(body, model=model)
            if name=='vercel_free':
                options=payload.get('providerOptions',{})
                routing=options.get('gateway',{}) if isinstance(options,dict) else {}
                if isinstance(routing,dict) and (routing.get('models') or routing.get('byok')):
                    raise ValueError('Vercel free models do not accept upstream model fallbacks or request-scoped BYOK')
            if name=='openrouter_free':
                options=payload.get('provider',{})
                payload['provider']={**(options if isinstance(options,dict) else {}),'max_price':{'prompt':0,'completion':0}}
            headers = {"content-type": "application/json", "user-agent": "codelaboon",
                       "accept-encoding": "identity"}
            credential = provider.credential() if hasattr(provider, "credential") else provider.api_key.strip()
            subscription = False
            if name == "chatgpt":
                credential, subscription = provider._credential()
            if credential:
                headers["authorization"] = f"Bearer {credential}"
            if api == "anthropic":
                if name in ('vercel','vercel_free'):
                    headers['anthropic-version']='2023-06-01'
                elif name != "claude":
                    raise ValueError("Messages requires a Claude model")
                else:
                    credential, mode = provider._credential()
                    headers = provider._headers(credential, mode)
                url = f"{provider.base_url.rstrip('/')}/messages"
            elif api == "google":
                if name != "gemini":
                    raise ValueError("GenerateContent requires a Gemini model")
                credential, mode = provider._credential()
                headers = provider._headers(credential, mode)
                payload.pop("model", None)
                streaming = payload.pop("stream", False)
                operation = "streamGenerateContent?alt=sse" if streaming else "generateContent"
                url = f"{provider.base_url.rstrip('/')}/models/{model}:{operation}"
            elif api == "responses":
                if name not in ("chatgpt","vercel","vercel_free"):
                    raise ValueError("Responses is only configured for ChatGPT")
                # _credential refuses custom URLs for account-session tokens.
                url = f"{provider.base_url.rstrip('/')}/responses"
                payload["store"] = False
            else:
                if name in ("claude", "gemini"):
                    raise ValueError("Select this model through its native protocol provider")
                if subscription:
                    raise ValueError("Select this ChatGPT model through the Responses provider")
                suffix = "/openai" if name == "pollinations" else "/chat/completions"
                url = f"{provider.base_url.rstrip('/')}{suffix}"
                if name == "freebuff":
                    from codelaboon import __version__
                    try:
                        credential, _ = provider._credential()
                        instance = provider._ensure_slot(credential, model)
                    except (ValueError, requests.RequestException) as error:
                        if self.health_checks:
                            from codelaboon import model_health
                            from codelaboon.model_health import observe,failure
                            observe(name,provider,model,failure(error))
                        if body.get("model") != "free":
                            raise
                        self.cooldowns[name] = time.monotonic() + 30
                        if self.health_checks:model_health.defer(name,provider,60)
                        failures.append("freebuff: admission failed")
                        continue
                    metadata = provider._completion_body(model, payload.get("messages", []), instance, payload)
                    payload = {**payload, "codebuff_metadata": metadata["codebuff_metadata"], "provider": metadata["provider"]}
                    url = f"{provider.base_url.rstrip('/')}/api/v1/chat/completions"
                    headers["authorization"] = f"Bearer {credential}"
                    headers["x-freebuff-client-version"] = __version__
            if name=='copilot':headers=provider.headers(payload.get('messages',[]))
            started=time.monotonic()
            try:
                transport = self.local if name == "local" else requests
                response = transport.post(url, headers=headers, json=payload,
                                          stream=True, timeout=timeout, allow_redirects=False)
            except requests.RequestException:
                if self.health_checks:
                    from codelaboon.model_health import observe
                    observe(name,provider,model,"unavailable")
                self.cooldowns[name] = time.monotonic() + 30
                if self.health_checks:routing_metrics.observe(name,provider,model,category,'failed',time.monotonic()-started)
                failures.append(f"{name}: connection failed")
                continue
            if body.get('model')=='free' and 200<=response.status_code<300:
                try:upstream_error=early_stream_error(response)
                except requests.RequestException:upstream_error='upstream stream failed before a reply'
                if upstream_error and too_long(200, upstream_error):
                    overflowed = True
                    failures.append(f'{name}: the conversation is too long')
                    response.close()
                    continue
                if upstream_error:
                    # Account gates can arrive as successful HTTP responses with SSE errors.
                    # Never forward a billing gate as a model reply or repeat that account.
                    failures.append(f'{name}: upstream rejected the request')
                    delay=300 if any(word in upstream_error.lower() for word in ('credit card','billing','payment','credit balance')) else 60
                    self.cooldowns[name]=time.monotonic()+delay
                    if self.health_checks:
                        from codelaboon import model_health
                        model_health.defer(name,provider,delay)
                    response.close()
                    continue
            if not 200 <= response.status_code < 300 and body.get("model") == "free":
                # A conversation that does not fit says nothing about the provider's health:
                # try a larger model, and report it if none takes it.
                try:refusal=response.text
                except (ValueError,requests.RequestException):refusal=''
                if too_long(response.status_code,refusal):
                    overflowed = True
                    failures.append(f'{name}: the conversation is too long')
                    response.close()
                    continue
            if not 200 <= response.status_code < 300 and self.health_checks and self.health_applies(name,provider):
                from codelaboon import model_health
                model_health.observe(name,provider,model,model_health.classify(response.status_code))
            if not 200 <= response.status_code < 300 and body.get("model") == "free":
                if name=='vercel_free':
                    try:detail=str(response.json()).lower()
                    except (ValueError,requests.RequestException):detail=''
                    if any(word in detail for word in ('credit card','billing','payment','credit balance')):
                        self.cooldowns[name]=time.monotonic()+300
                        if self.health_checks:
                            from codelaboon import model_health
                            model_health.defer(name,provider,300)
                failures.append(f"{name}: HTTP {response.status_code}")
                from codelaboon import model_health
                if self.health_checks:
                    model_health.observe(name,provider,model,model_health.classify(response.status_code))
                if response.status_code in (401,402,403,429) or response.status_code>=500:
                    delay=max(retry_delay(response),int(self.cooldowns.get(name,0)-time.monotonic()))
                    self.cooldowns[name] = time.monotonic() + delay
                    if self.health_checks:model_health.defer(name,provider,delay)
                if self.health_checks:routing_metrics.observe(name,provider,model,category,'failed',time.monotonic()-started)
                response.close()
                continue
            if response.status_code == 429:
                from codelaboon import limits
                delay = retry_delay(response)
                limits.spent(f"{name}/{model}", delay)
                if delay > 120 and os.environ.get("CODELABOON_HEADLESS_TASK") == "1":
                    # Engines retry a 429 silently until the cycle runs out of time. A long
                    # wait is a spent limit: say so now, so the orchestrator can switch.
                    response.close()
                    raise ValueError(f"Rate limit reached for {name}/{model}; it resets in {delay} seconds.")
            from codelaboon import limits
            limits.observe(f"{name}/{model}", getattr(response, "headers", None))
            if body.get("model") == "free":
                response.codelaboon_route = f"{name}/{model}"
            if self.health_checks and api=='chat' and routing_metrics.enabled():
                return routing_metrics.MeasuredResponse(response,name,provider,model,category,started)
            return response
        waits=[max(1,int(until-time.monotonic())) for until in self.cooldowns.values() if until>time.monotonic()]
        if overflowed:
            # Worded so that engines recognise it and compact instead of retrying.
            raise ValueError("prompt is too long: context_length_exceeded, the conversation is over the "
                             "maximum context length of the available free models")
        raise FreeRoutingUnavailable("No free coding model answered. " + "; ".join(failures)+". The local gateway is running; upstream providers are unavailable. No paid fallback was used.",min(waits) if waits else 60)


def handler(gateway):
    class Handler(BaseHTTPRequestHandler):
        # HTTP/1.1 + chunked transfer encoding: streaming replies are
        # delimited explicitly instead of by connection close, which some
        # fetch implementations buffer until EOF.
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):
            pass

        def authorized(self):
            return (secrets.compare_digest(self.headers.get("Authorization", ""), f"Bearer {gateway.token}")
                    or secrets.compare_digest(self.headers.get("x-api-key", ""), gateway.token)
                    or secrets.compare_digest(self.headers.get("x-goog-api-key", ""), gateway.token))

        def document(self, status, value):
            data = json.dumps(value).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            if status == 400:
                # Engines otherwise keep repeating a request whose error mentions a limit.
                self.send_header("x-should-retry", "false")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.authorized():
                return self.document(401, {"error": {"message": "Unauthorized"}})
            path=urlsplit(self.path)
            if path.path == "/v1/work/status":
                from codelaboon.work import status
                try:
                    state = status()
                    return self.document(200, {key: state[key] for key in
                        ("running", "paused", "completed", "pending", "cooldowns")})
                except (OSError, ValueError, KeyError):
                    return self.document(200, {"running": False, "pending": [], "completed": 0})
            if path.path != "/v1/models":
                return self.document(404, {"error": {"message": "Unknown endpoint"}})
            rows=[
                {"id": row["id"], "object": "model", "type": "model", "display_name": row["name"],
                 "created_at": "1970-01-01T00:00:00Z",
                 "owned_by": "codelaboon"}
                for row in gateway.models()
            ]
            query=parse_qs(path.query,keep_blank_values=True)
            try:
                if any(len(query[key])!=1 for key in ('limit','after_id','before_id') if key in query):
                    raise ValueError('Pagination parameters must not be repeated')
                if 'after_id' in query and 'before_id' in query:
                    raise ValueError('Choose after_id or before_id, not both')
                limit=int(query['limit'][0]) if 'limit' in query else (20 if self.headers.get('anthropic-version') else max(1,len(rows)))
                if not 1<=limit<=1000 and 'limit' in query:raise ValueError('Model page limit must be between 1 and 1000')
                start,end=0,len(rows)
                identifiers=[row['id'] for row in rows]
                if 'after_id' in query:start=identifiers.index(query['after_id'][0])+1
                if 'before_id' in query:end=identifiers.index(query['before_id'][0])
                if 'before_id' in query:
                    start=max(0,end-limit);more=start>0
                else:
                    more=start+limit<end;end=min(end,start+limit)
                rows=rows[start:end]
            except ValueError:
                return self.document(400,{'type':'error','error':{'type':'invalid_request_error','message':'Invalid model pagination parameters or unknown cursor'}})
            self.document(200, {"object": "list", "data":rows,"has_more":more,
                "first_id":rows[0]['id'] if rows else None,"last_id":rows[-1]['id'] if rows else None})

        def do_POST(self):
            if not self.authorized():
                # Drain any request body so keep-alive parsing of the next
                # request cannot consume it as a request line.
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                if 0 < length <= 32 * 1024 * 1024:
                    self.rfile.read(length)
                else:
                    self.close_connection = True
                return self.document(401, {"error": {"message": "Unauthorized"}})
            path = urlsplit(self.path)
            api = {"/v1/chat/completions": "chat", "/v1/responses": "responses", "/v1/messages": "anthropic", "/v1/messages/count_tokens": "anthropic"}.get(path.path)
            google = None
            for prefix in ("/v1/models/", "/v1beta/models/"):
                if path.path.startswith(prefix):
                    google, separator, operation = unquote(path.path[len(prefix):]).rpartition(":")
                    if separator and operation in ("generateContent", "streamGenerateContent"):
                        api = "google"
            if api is None:
                return self.document(404, {"error": {"message": "Unknown endpoint"}})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 32 * 1024 * 1024:
                    raise ValueError("Invalid request size")
                body = json.loads(self.rfile.read(length))
                if path.path == "/v1/messages/count_tokens":
                    if not isinstance(body, dict):
                        raise ValueError("Expected an object")
                    # No provider tokenizer is available; use a conservative local
                    # estimate for client context management, never billing.
                    size = len(json.dumps({key: body.get(key, []) for key in
                                          ("system", "messages", "tools")}, ensure_ascii=False).encode())
                    return self.document(200, {"input_tokens": (size + 2) // 3})
                if api == "google" and isinstance(body, dict):
                    body = dict(body, model=google, stream=operation == "streamGenerateContent")
                if not isinstance(body, dict) or not isinstance(body.get("model"), str):
                    raise ValueError("Expected an object with a model")
                requester.connection = self.connection
                response = gateway.request(body, api)
            except FreeRoutingUnavailable as error:
                data=json.dumps({'type':'error','error':{'type':'overloaded_error','message':str(error),'retry_after':error.retry_after}}).encode()
                self.send_response(503);self.send_header('Content-Type','application/json')
                self.send_header('Retry-After',str(error.retry_after));self.send_header('Content-Length',str(len(data)))
                self.end_headers();self.wfile.write(data);return
            except (ValueError, TypeError) as error:
                return self.document(400, {"error": {"message": str(error)}})
            except requests.RequestException:
                return self.document(502, {"error": {"message": "Provider connection failed"}})
            try:
                self.send_response(response.status_code)
                content_type = response.headers.get("Content-Type", "application/json")
                requested_stream = bool(body.get("stream"))
                if requested_stream and api == "chat" and response.status_code < 400:
                    # We normalize the reply into SSE below, whatever shape
                    # the upstream chose to answer with.
                    content_type = "text/event-stream"
                self.send_header("Content-Type", content_type)
                if isinstance(content_type, str) and "text/event-stream" in content_type:
                    # streamed token-by-token: forbid any intermediary buffering
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("X-Accel-Buffering", "no")
                route = getattr(response, "codelaboon_route", None)
                if isinstance(route, str) and route.isascii() and route.isprintable():
                    self.send_header("X-Codelaboon-Route", route)
                self.send_header("Transfer-Encoding", "chunked")
                # One request per connection (as before HTTP/1.1): clients
                # must not pool this connection for a follow-up request.
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass
                if requested_stream and api == "chat":
                    chunks = normalize_chat_stream(stream_bytes(response), body.get("model", ""))
                else:
                    # stream_bytes reads whatever is available right now;
                    # iter_content(chunk_size=None) would wait for EOF.
                    chunks = stream_bytes(response)
                for chunk in chunks:
                    if isinstance(chunk, str):
                        chunk = chunk.encode("utf-8")
                    if not chunk:
                        continue
                    self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, requests.RequestException, ValueError):
                pass
            finally:
                response.close()
                self.close_connection = True
    return Handler


class GatewayServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # An engine closing its idle connection on exit is not an error to print over its output.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


@contextmanager
def serve(providers,task_class=None,*,port=0,token=None,model_alias=None,reload_providers=None):
    gateway = Gateway(providers,task_class=task_class)
    if reload_providers is not None:
        from codelaboon.connections import revision
        gateway.reload_providers=reload_providers;gateway.connection_revision=revision()
    if token is not None:
        if not isinstance(token,str) or len(token)<32 or not token.isascii() or any(c.isspace() for c in token):
            raise ValueError('Gateway token must contain at least 32 non-whitespace ASCII characters')
        gateway.token=token
    gateway.model_alias=model_alias
    server = GatewayServer(("127.0.0.1", port), handler(gateway))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield gateway, f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        gateway.closed.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        gateway.local.close()
        # Native formats remain authoritative; centralize completed conversations
        # after each engine closes without changing any upstream database.
        try:
            from codelaboon.session_transfer import sync_private
            sync_private()
        except (OSError, ValueError):
            pass
