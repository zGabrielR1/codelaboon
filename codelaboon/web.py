"""Loopback-only web workspace. Credentials remain in the provider adapters."""
import json
import hashlib
import os
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

from codelaboon.cli import CodelaboonCLI
from codelaboon.paths import config_dir

STATIC = Path(__file__).with_name("static")


def saved_access_key():
    """The key that lets a browser into the workspace, kept so that bookmarks keep working."""
    path = config_dir() / "web-key"
    for attempt in (1, 2):
        try:
            key = path.read_text(encoding="ascii").strip()
            if len(key) >= 32:
                return key
            path.unlink()
        except FileNotFoundError:
            pass
        except UnicodeError:
            path.unlink()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue  # Another server is writing it.
        key = secrets.token_urlsafe(32)
        with os.fdopen(descriptor, "w", encoding="ascii") as stream:
            stream.write(key)
        return key
    raise OSError(f"{path} could not be created.")


def provider_failure(error, provider=None):
    """What to tell the person when a chat request fails: the provider's own answer, without secrets."""
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    if not isinstance(status, int):
        return "Provider request failed. Check credentials, model availability, and connection, then retry."
    try:
        body = response.json()
        detail = body.get("error") or body.get("detail") or body.get("message")
        if isinstance(detail, dict):
            detail = detail.get("message")
    except (ValueError, AttributeError):
        detail = None  # An HTML error page or similar says nothing useful.
    if not isinstance(detail, str) or not detail.strip():
        return f"The provider answered HTTP {status}. Try another model or retry later."
    from codelaboon.task_changes import redact
    key = getattr(provider, "api_key", None)
    if isinstance(key, str) and len(key) >= 4:
        detail = detail.replace(key, "[redacted]")
    detail = " ".join(redact(detail).split())[:300]
    return f"The provider answered HTTP {status}: {detail}"


def conversation_too_long(error):
    """Whether a chat failed only because the conversation no longer fits the model."""
    from codelaboon.context_window import too_long
    response = getattr(error, "response", None)
    status = getattr(response, "status_code", None)
    if not isinstance(status, int):
        return too_long(0, str(error))
    return too_long(status, getattr(response, "text", None))


def newer_install():
    """The version now on disk, when this server is still running a different one."""
    import re

    import codelaboon
    try:
        text = Path(codelaboon.__file__).read_text(encoding="utf-8")
    except OSError:
        return ""  # In the middle of being replaced; ask again later.
    found = re.search(r'__version__ = "([^"]+)"', text)
    return found.group(1) if found and found.group(1) != codelaboon.__version__ else ""


def create_server(port=8765, cli=None):
    from codelaboon import desktop, free_auto, model_health

    cli = cli or CodelaboonCLI()
    cli.load_providers()
    token = secrets.token_urlsafe(32)
    from codelaboon.connections import ACCOUNT_PROVIDERS,changed
    auth_providers=ACCOUNT_PROVIDERS
    auth_states = {name: {"status": "idle"} for name in auth_providers}
    auth_lock = threading.Lock()
    from providers.browser_sites import SITES as browser_sites
    site_logins = {}
    task_lock=threading.Lock()
    task_requests={}
    desktop_browser = desktop.Browser()

    class WorkspaceServer(ThreadingHTTPServer):
        def __init__(self, *args):
            super().__init__(*args)
            # Loopback is open to every account and process on the machine, so a browser
            # has to show a key before it is given the token.
            self.access_key = secrets.token_urlsafe(32)
            self.one_time_keys = set()

        def session_cookie(self):
            return f"codelaboon_{self.server_port}={self.access_key}"

        def server_close(self):
            try:
                from codelaboon import agent_sessions
                agent_sessions.stop_all()
                desktop_browser.close()
            finally:
                super().server_close()

    def login_job(provider):
        import importlib

        module = importlib.import_module(f"codelaboon.{provider}_auth")
        try:
            if provider=="copilot":module.login(notify=lambda row:auth_states[provider].update(row))
            else:
                def report(message):
                    text=str(message)[:2000]
                    with auth_lock:
                        if text.startswith(('https://','http://127.0.0.1:')):auth_states[provider]['verification_uri']=text
                        else:auth_states[provider]['message']=text
                module.login(report=report)
            changed()
        except Exception:
            auth_states[provider].clear()
            auth_states[provider].update(status="failed",message='Sign-in could not finish. Retry, or run codelaboon login '+provider+' to inspect the provider response.')
            return
        auth_states[provider].clear()
        auth_states[provider].update(status="connected",message='Connected. This sign-in is shared with the web workspace and engines.')
        try:
            cli.load_providers()
        except Exception:
            pass

    def effective_settings():
        from codelaboon import execution_policy, model_health, routing_metrics, settings as workspace_settings, update
        values = workspace_settings.load()
        values["routing_preset"] = routing_metrics.preset()
        values["model_checks"] = model_health.enabled()
        values["routing_metrics"] = routing_metrics.enabled()
        values["update_checks"] = update.checks_enabled()
        try:
            values["full_access_default"] = execution_policy.full_access()
        except ValueError:
            values["full_access_default"] = False
        return values

    def site_login(site):
        from providers import browser_headless

        row = browser_sites[site]
        try:
            browser_headless.login(site, label=row["label"], start_url=row["start_url"], interactive=False)
            site_logins[site] = {"status": "done", "message": "Sign-in window closed. Use Test to confirm."}
        except (ValueError, RuntimeError, OSError) as error:
            site_logins[site] = {"status": "failed", "message": str(error)[:400]}

    def browser_rows():
        from providers import browser_sessions
        from providers.browser_chat import browser_status

        rows = []
        for site, row in list(browser_sites.items()):
            provider = cli.providers.get(row["provider"])
            if provider:
                rows.append({"id": site, "label": row["label"], "provider": row["provider"],
                             "enabled": bool(provider.validate_api_key()), "hint": browser_status(site)["hint"],
                             "models": browser_sessions.cached_models(site), "login": site_logins.get(site, {})})
        return rows

    def engines_report():
        from codelaboon import autonomy
        from codelaboon.engine_tasks import catalog
        from codelaboon.work import configuration

        pool = {}
        try:
            pool = autonomy.pool_state(configuration()[2])
        except (OSError, ValueError):
            pass
        from codelaboon import limits
        return {"engines": catalog(), "pool": limits.report(pool)}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, status, body, content_type="application/json"):
            data = json.dumps(body).encode() if content_type == "application/json" else body
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # The browser stopped waiting or closed the tab.

        def admit(self, url):
            """Swap the key in a link for a cookie, so it does not stay in the address bar."""
            query = parse_qsl(url.query, keep_blank_values=True)
            given = [value for name, value in query if name == "key"]
            if not given or url.path.startswith("/api/"):
                return False
            key = given[0].encode()
            used = next((one for one in list(self.server.one_time_keys) if secrets.compare_digest(one.encode(), key)), None)
            if used:
                self.server.one_time_keys.discard(used)
            elif not secrets.compare_digest(self.server.access_key.encode(), key):
                return False
            rest = urlencode([(name, value) for name, value in query if name != "key"])
            self.send_response(303)
            self.send_header("Location", "/" + url.path.lstrip("/") + ("?" + rest if rest else ""))
            self.send_header("Set-Cookie", self.server.session_cookie() + "; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True

        def admitted(self):
            expected = self.server.session_cookie().encode()
            return any(secrets.compare_digest(part.strip().encode(), expected)
                       for part in self.headers.get("Cookie", "").split(";"))

        def trusted(self):
            expected = f"127.0.0.1:{self.server.server_port}"
            return self.headers.get("Host") == expected and self.headers.get("Origin", f"http://{expected}") == f"http://{expected}"

        def do_GET(self):
            if not self.trusted():
                return self.respond(403, {"error": "Use the printed loopback URL"})
            url = urlsplit(self.path)
            if self.admit(url):
                return
            if url.path == '/api/session':
                if not self.admitted():
                    return self.respond(403, {'error': 'Open the link that codelaboon web printed in its terminal, then reload.'})
                from codelaboon import __version__
                import platform
                return self.respond(200,{'token':token,'version':__version__,'workspace':str(Path.cwd().resolve()),'platform':platform.system()})
            if url.path == '/api/settings':
                if self.headers.get('X-Codelaboon-Token') != token:
                    return self.respond(403, {'error': 'Reload this workspace and retry'})
                return self.respond(200, effective_settings())
            if url.path in ('/api/task-chat','/api/tasks','/api/tasks/logs','/api/tasks/messages','/api/tasks/settings','/api/tasks/changes','/api/tasks/models','/api/tasks/attempts','/api/tasks/gui'):
                if self.headers.get('X-Codelaboon-Token') != token:
                    return self.respond(403,{'error':'Reload this workspace and retry'})
                from codelaboon import task_api
                try:
                    if url.path=='/api/task-chat':
                        from codelaboon.task_chat import document
                        return self.respond(200,document(parse_qs(url.query).get('task',[''])[0]))
                    if url.path=='/api/tasks/gui':
                        return self.respond(200,task_api.gui_desktop(parse_qs(url.query).get('task',[''])[0]))
                    if url.path=='/api/tasks/attempts':return self.respond(200,task_api.attempts(parse_qs(url.query).get('task',[''])[0]))
                    if url.path=='/api/tasks/models':return self.respond(200,task_api.model_choices(cli, parse_qs(url.query).get('engine',[''])[0]))
                    if url.path=='/api/tasks/settings':return self.respond(200,task_api.settings(parse_qs(url.query).get('task',[''])[0]))
                    if url.path=='/api/tasks/changes':return self.respond(200,task_api.changes(parse_qs(url.query).get('task',[''])[0]))
                    if url.path == '/api/tasks/messages':
                        return self.respond(200,task_api.conversation(parse_qs(url.query).get('task',[''])[0]))
                    if url.path == '/api/tasks/logs':
                        identity=parse_qs(url.query).get('task',[''])[0]
                        return self.respond(200,task_api.logs(identity,parse_qs(url.query).get('attempt',[None])[0]))
                    return self.respond(200,task_api.snapshot())
                except (OSError,ValueError,KeyError,TypeError):
                    return self.respond(400,{'error':'Task state could not be read. Check worker configuration and retry.'})
            if url.path in ('/api/agent/job','/api/agent/history','/api/agent/sessions','/api/agent/list','/api/agent/activity'):
                if self.headers.get('X-Codelaboon-Token') != token:
                    return self.respond(403, {'error': 'Reload this workspace and retry'})
                from codelaboon import agent_sessions
                query={name:values[0] for name,values in parse_qs(url.query).items()}
                try:
                    if url.path=='/api/agent/activity':
                        from codelaboon import agent_hub
                        running=[{k:r.get(k) for k in ('run','agent','session','project','task')} for r in agent_hub.runs() if not r.get('done')]
                        busy=[r for r in agent_hub.saved_sessions(agent_sessions.environment,30) if r['working']]
                        return self.respond(200,{'running':running,'working':busy})
                    if url.path=='/api/agent/list':
                        return self.respond(200,{'agents':agent_sessions.agents()})
                    if url.path=='/api/agent/job':
                        return self.respond(200,agent_sessions.poll(query.get('id',''),int(query.get('after','0'))))
                    if url.path=='/api/agent/history':
                        return self.respond(200,agent_sessions.history(query.get('agent',''),query.get('session',''),query.get('project','')))
                    return self.respond(200,{'sessions':agent_sessions.sessions(query.get('agent',''),query.get('project',''))})
                except (ValueError,OSError,KeyError,TypeError) as error:
                    return self.respond(400,{'error':str(error)[:600]})
            from codelaboon import web_features
            if url.path in web_features.GET:
                if self.headers.get('X-Codelaboon-Token') != token:
                    return self.respond(403, {'error': 'Reload this workspace and retry'})
                try:
                    status, value, mime = web_features.get(url.path, url.query)
                except (ValueError, OSError) as error:
                    return self.respond(400, {'error': str(error)[:400]})
                return self.respond(status, value, mime) if mime else self.respond(status, value)
            if url.path == '/api/engines':
                if self.headers.get('X-Codelaboon-Token') != token:
                    return self.respond(403, {'error': 'Reload this workspace and retry'})
                try:
                    return self.respond(200, engines_report())
                except (OSError, ValueError, KeyError):
                    return self.respond(500, {'error': 'Engine status could not be read.'})
            if url.path == '/api/runtime':
                if self.headers.get('X-Codelaboon-Token') != token:
                    return self.respond(403, {'error': 'Reload this workspace and retry'})
                from codelaboon import runtime_management
                try:
                    return self.respond(200, {
                        'runtimes': [runtime_management.inspect(engine) for engine in runtime_management.ENGINES],
                        'last_update': runtime_management.read_receipt(),
                    })
                except (OSError, ValueError, KeyError):
                    return self.respond(500, {'error': 'Runtime status could not be read. Run codelaboon runtime status.'})
            if url.path=='/api/connections':
                if self.headers.get('X-Codelaboon-Token')!=token:return self.respond(403,{'error':'Reload this workspace and retry'})
                from codelaboon.connections import KEY_PROVIDERS
                cli.load_providers()
                try:
                    from codelaboon.compatible_endpoints import inspect_endpoints
                    compatible = inspect_endpoints()
                except Exception:
                    compatible = []
                sites = browser_rows()
                from codelaboon import mcp_servers
                try:
                    mcp = mcp_servers.rows()
                except ValueError:
                    mcp = []
                return self.respond(200,{'mcp':mcp,'connections':[{'id':name,'kind':'account' if name in auth_providers else 'key','configured':bool(cli.providers[name].validate_api_key()) if name in cli.providers else False,'login':dict(auth_states.get(name,{}))} for name in (*auth_providers,*KEY_PROVIDERS)],'shared':True,'compatible':compatible,
                                         'browser_sites': sites,
                                         **{(row['id'] + '_browser'): {'enabled': row['enabled'], 'hint': row['hint']} for row in sites}})
            if url.path == '/api/news':
                if self.headers.get('X-Codelaboon-Token')!=token:return self.respond(403,{'error':'Reload this workspace and retry'})
                from codelaboon import news
                return self.respond(200, news.snapshot())
            if url.path == "/api/auth/status":
                provider = parse_qs(url.query).get("provider", ["chatgpt"])[0]
                if provider not in auth_providers:
                    return self.respond(404, {"error": "Unknown sign-in provider"})
                return self.respond(200, auth_states[provider])
            if url.path == "/api/version":
                return self.respond(200, {"updated": newer_install()})
            if url.path == "/api/providers":
                providers = [{"name": n, "configured": p.validate_api_key(), "keyless": p.keyless,
                              "label": getattr(type(p), "display_name", n),
                              "endpoint": getattr(p, "compatible_endpoint", False) is True} for n, p in sorted(cli.providers.items())]
                providers.append({"name": free_auto.AUTO_PROVIDER, "configured": True, "keyless": False,
                                  "label": "Free (Auto)"})
                return self.respond(200, {"token": token, "providers": providers})
            if url.path == "/api/models":
                name = parse_qs(url.query).get("provider", [""])[0]
                if name == free_auto.AUTO_PROVIDER:
                    free_auto.discover(cli.providers)
                    models = [free_auto.AUTO_MODEL]
                    models.extend(f"{provider}/{model}" for provider, model, _
                                  in free_auto.candidates(cli.providers, include_unchecked=True))
                    return self.respond(200, {"models": models})
                if name not in cli.providers:
                    return self.respond(404, {"error": "Unknown provider"})
                try:
                    models = cli.providers[name].list_models()
                    names = getattr(cli.providers[name], "model_names", {})
                    names = dict(names) if isinstance(names, dict) else {}
                    if getattr(cli.providers[name], "compatible_endpoint", False) is True:
                        models, seen = model_health.describe(name, cli.providers[name], models)
                        names.update(seen)
                    from codelaboon.context_window import sizes
                    return self.respond(200, {"models": models, "names": names,
                                              "context": sizes(cli.providers[name])})
                except Exception:
                    return self.respond(502, {"error": "Model discovery failed. Check provider configuration and retry."})
            assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css"), "/logo.svg": ("logo.svg", "image/svg+xml"),
                      '/tasks':('tasks.html','text/html; charset=utf-8'),'/tasks.js':('tasks.js','text/javascript; charset=utf-8'),'/tasks.css':('tasks.css','text/css')}
            assets.update({'/connections':('connections.html','text/html; charset=utf-8'),'/connections.js':('connections.js','text/javascript; charset=utf-8'),'/task-actions.js':('task-actions.js','text/javascript; charset=utf-8'),'/settings.js':('settings.js','text/javascript; charset=utf-8')})
            assets.update({'/news':('news.html','text/html; charset=utf-8'),'/news.js':('news.js','text/javascript; charset=utf-8')})
            assets.update({
                "/desktop": ("desktop.html", "text/html; charset=utf-8"),
                "/desktop.js": ("desktop.js", "text/javascript; charset=utf-8"),
            })
            assets.update({name: (name[1:], "text/javascript; charset=utf-8") for name in ("/shell.js", "/task-extra.js", "/engines.js", "/markdown.js", "/web-providers.js", "/operator.js", "/agent.js")})
            assets["/engines"] = ("engines.html", "text/html; charset=utf-8")
            if url.path not in assets:
                return self.respond(404, {"error": "Not found"})
            file, mime = assets[url.path]
            return self.respond(200, (STATIC / file).read_bytes(), mime)

        def do_POST(self):
            if not self.trusted() or self.headers.get("X-Codelaboon-Token") != token:
                return self.respond(403, {"error": "Reload this workspace and retry"})
            from codelaboon import web_features
            if self.path in web_features.POST:
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= web_features.MAX_BODY:
                        return self.respond(413, {"error": "Request is too large."})
                    body = json.loads(self.rfile.read(length))
                    if not isinstance(body, dict):
                        raise ValueError("Invalid request.")

                    def reload_providers():
                        changed()
                        cli.load_providers()

                    return self.respond(*web_features.post(self.path, body, reload_providers))
                except (ValueError, RuntimeError, OSError) as error:
                    return self.respond(400, {"error": str(error)[:400]})
            if self.path == "/api/desktop":
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 65536:
                        return self.respond(413, {"error": "Desktop request is too large."})
                    body = json.loads(self.rfile.read(length))
                    if not isinstance(body, dict):
                        raise ValueError("Invalid desktop request.")
                    action = body.get("action")
                    if action in ("agents", "pause_agent", "resume_agent"):
                        from codelaboon import desktop_agents
                        result = (desktop_agents.list_agents() if action == "agents" else
                                  desktop_agents.control_agent(body.get("agent"), action.removesuffix("_agent")))
                    elif action == "terminal":
                        result = desktop.open_workspace_terminal()
                    elif action == "pick_folder":
                        result = desktop.pick_folder(body.get("path"))
                    elif action == "open_folder":
                        result = desktop.open_folder(body.get("path"))
                    elif action == "command":
                        result = desktop.run_command(body.get("argv"))
                    elif action in ("navigate", "snapshot", "click", "fill", "close"):
                        result = desktop_browser.call(action, url=body.get("url"),
                                                      selector=body.get("selector"), text=body.get("text"))
                    else:
                        raise ValueError("Unknown desktop action.")
                    return self.respond(200, result)
                except (ValueError, OSError, RecursionError) as error:  # RecursionError: absurdly nested JSON.
                    return self.respond(400, {"error": str(error)[:500]})
            if self.path == '/api/doctor':
                import contextlib, io
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    healthy = cli.doctor()
                return self.respond(200, {"healthy": bool(healthy), "output": output.getvalue()[-20000:]})
            if self.path.startswith("/api/") and self.path.split("/")[2].removesuffix("-browser") in browser_sites \
                    and self.path.split("/")[2].endswith("-browser"):
                site_name = self.path.split("/")[2].removesuffix("-browser")
                browser = cli.providers.get(browser_sites[site_name]["provider"])
                if browser is None:
                    return self.respond(404, {"error": "Browser provider is unavailable."})
                action = self.path.rsplit("/", 1)[-1]
                try:
                    if action in ("setup", "login"):
                        if site_name == "claude":
                            from providers.claude.browser_provider import enable

                            manifest = enable()
                        else:
                            from providers.browser_chat import enable_site

                            manifest = enable_site(site_name)
                        changed()
                        if action == "login" and site_logins.get(site_name, {}).get("status") != "pending":
                            site_logins[site_name] = {"status": "pending"}
                            threading.Thread(target=site_login, args=(site_name,), daemon=True).start()
                        return self.respond(200, {"manifest": str(manifest)})
                    if action == "forget":
                        from providers import browser_sessions

                        browser_sessions.forget(site_name)
                        return self.respond(200, {"forgotten": True})
                    if not browser.validate_api_key():
                        return self.respond(400, {"error": "Enable the browser provider first."})
                    if action == "models":
                        from providers.browser_chat import discover_models

                        return self.respond(200, {"models": discover_models(site_name)})
                    if action != "test":
                        return self.respond(404, {"error": "Not found"})
                    if site_name == "claude":
                        from providers.claude.browser_provider import test_connection

                        test_connection(browser)
                    else:
                        from providers.browser_chat import test_site

                        test_site(site_name)
                    return self.respond(200, {"connected": True})
                except ValueError as error:
                    return self.respond(502, {"error": str(error)})
                except OSError:
                    return self.respond(502, {"error": "Could not access the local browser setup. Check your installation and retry."})
            if self.path in ('/api/agent/send','/api/agent/stop'):
                from codelaboon import agent_sessions
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=agent_sessions.MAX_MESSAGE*6:raise ValueError('The message is too long.')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('Invalid request.')
                    if self.path.endswith('/stop'):
                        return self.respond(200,agent_sessions.stop(body.get('id')))
                    return self.respond(200,agent_sessions.send(str(body.get('agent') or ''),body.get('message'),
                        session=body.get('session') or '',project=body.get('project') or '',
                        model=str(body.get('model') or ''),auto=body.get('auto') is True))
                except (ValueError,OSError,TypeError) as error:
                    return self.respond(400,{'error':str(error)[:600]})
            if self.path=='/api/settings':
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=20000:raise ValueError('Invalid settings size')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('Settings must be an object')
                    from codelaboon import settings as workspace_settings
                    saved=workspace_settings.save(body)
                    if 'routing_preset' in body:
                        from codelaboon.paths import config_dir
                        from codelaboon.watch import save as watch_save
                        watch_save(config_dir()/'routing.json',{'preset':saved['routing_preset']})
                    changed()
                    return self.respond(200, effective_settings())
                except (OSError,ValueError,TypeError) as error:
                    return self.respond(400,{'error':str(error)[:300]})
            if self.path=='/api/providers/configure':
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=20000:raise ValueError('Invalid provider settings size')
                    body=json.loads(self.rfile.read(length));name=body.get('provider');key=body.get('api_key')
                    from codelaboon.connections import KEY_PROVIDERS
                    if name not in KEY_PROVIDERS:raise ValueError('Use account login for this provider')
                    if not isinstance(key,str) or not key.strip() or len(key)>16000 or any(ord(c)<32 for c in key):raise ValueError('Enter a nonempty API key')
                    from config.providers import save_provider_config
                    existing=cli._current_provider_config(name);existing['api_key']=key.strip()
                    if not save_provider_config(name,existing):raise ValueError('Could not save provider settings')
                    changed();cli.load_providers();return self.respond(200,{'provider':name,'configured':True})
                except (OSError,ValueError,TypeError,AttributeError):return self.respond(400,{'error':'Provider settings could not be saved. Check the provider and key.'})
            if self.path in ('/api/mcp','/api/mcp/remove'):
                from codelaboon import mcp_servers
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=4000:raise ValueError('Invalid server settings size')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('Invalid server settings')
                    name=str(body.get('name') or '')
                    if self.path.endswith('/remove'):mcp_servers.remove(name)
                    else:mcp_servers.add(name,str(body.get('url') or ''),str(body.get('token_env') or '') or None)
                    return self.respond(200,{'mcp':mcp_servers.rows()})
                except (OSError,ValueError) as error:
                    return self.respond(400,{'error':str(error)[:300]})
            if self.path in ('/api/compatible','/api/compatible/remove','/api/compatible/update','/api/compatible/detect'):
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=20000:raise ValueError('Invalid endpoint settings size')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('Invalid endpoint settings')
                    from codelaboon.compatible_endpoints import add_endpoint,detect_free_models,find_endpoint,inspect_endpoints,remove_endpoint,update_endpoint
                    if self.path.endswith('/detect'):
                        found=find_endpoint(str(body.get('endpoint') or ''))
                        if found is None:return self.respond(404,{'error':'No such compatible endpoint'})
                        return self.respond(200,{'detected':detect_free_models(found),'configured':found.get('free_models') or []})
                    if self.path.endswith('/update'):
                        found=find_endpoint(str(body.get('endpoint') or ''))
                        if found is None:return self.respond(404,{'error':'No such compatible endpoint'})
                        changes={}
                        for field in ('name','base_url','signup_url'):
                            if isinstance(body.get(field),str) and body.get(field).strip():changes[field]=body[field]
                        if 'api_key' in body:changes['api_key']=body.get('api_key') or ''
                        if 'free' in body:changes['free']=body.get('free') is True
                        if 'enabled' in body:changes['enabled']=body.get('enabled') is not False
                        if 'free_models' in body:
                            answer=body.get('free_models')
                            if isinstance(answer,str) and answer.strip().lower()=='auto':changes['free_models']=detect_free_models({**found,**changes})
                            else:changes['free_models']=answer
                        updated=update_endpoint(found['id'],changes)
                        if updated is None:return self.respond(404,{'error':'No such compatible endpoint'})
                        changed();cli.load_providers();return self.respond(200,{'endpoint':inspect_endpoints([updated])[0]})
                    if self.path.endswith('/remove'):
                        removed=remove_endpoint(str(body.get('endpoint') or ''))
                        if removed is None:return self.respond(404,{'error':'No such compatible endpoint'})
                        changed();cli.load_providers();return self.respond(200,{'removed':removed['id'],'compatible':inspect_endpoints()})
                    endpoint=add_endpoint({'name':body.get('name'),'base_url':body.get('base_url'),
                        'api_key':body.get('api_key') or '','free':body.get('free') is True,
                        'free_models':body.get('free_models') or '',
                        'keyless':body.get('keyless') is True,'signup_url':body.get('signup_url') or ''})
                    changed();cli.load_providers();return self.respond(200,{'endpoint':inspect_endpoints([endpoint])[0],'compatible':inspect_endpoints()})
                except (OSError,ValueError,TypeError,AttributeError) as error:
                    return self.respond(400,{'error':str(error)[:300]})
            if self.path in ('/api/tasks','/api/tasks/control','/api/tasks/messages','/api/tasks/settings','/api/tasks/worker','/api/tasks/open','/api/tasks/gui','/api/tasks/notepad'):
                from codelaboon import task_api
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=131072:return self.respond(413,{'error':'Task request is too large'})
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('Invalid task request')
                    if self.path=='/api/tasks/open':
                        from codelaboon.task_launch import launch
                        request_id=body.get('request_id')
                        if not isinstance(request_id,str) or not 1<=len(request_id)<=64:raise ValueError('Provide an engine launch request ID')
                        digest=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
                        cache_key=('engine',request_id)
                        with task_lock:
                            previous=task_requests.get(cache_key)
                            if previous:
                                if previous[0]!=digest:raise ValueError('Engine launch request ID was reused with different data')
                                result=previous[1]
                            else:
                                result=launch(body.get('task'),body.get('engine'))
                                if len(task_requests)>=128:task_requests.pop(next(iter(task_requests)))
                                task_requests[cache_key]=(digest,result)
                    elif self.path=='/api/tasks/gui':
                        with task_lock:
                            result=task_api.gui_desktop(body.get('task'),body)
                    elif self.path=='/api/tasks/worker':
                        with task_lock:result=task_api.worker_control(body.get('action'))
                    elif self.path=='/api/tasks/settings':
                        with task_lock:result=task_api.settings(body.get('task'),body)
                    elif self.path=='/api/tasks/messages':
                        with task_lock:result=task_api.message(body)
                    elif self.path=='/api/tasks/notepad':
                        with task_lock:result=task_api.notepad(body.get('task'),body)
                    elif self.path=='/api/tasks':
                        request_id=body.get('request_id')
                        if not isinstance(request_id,str) or not 1<=len(request_id)<=64:
                            raise ValueError('Provide a queue request ID')
                        digest=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
                        with task_lock:
                            previous=task_requests.get(request_id)
                            if previous:
                                if previous[0]!=digest:raise ValueError('Queue request ID was reused with different data')
                                result=previous[1]
                            else:
                                result=task_api.enqueue(body)
                                if len(task_requests)>=128:task_requests.pop(next(iter(task_requests)))
                                task_requests[request_id]=(digest,result)
                    else:result=task_api.control(body['task'],body['action'],body.get('message',''))
                    return self.respond(202,result)
                except (OSError,ValueError,KeyError,TypeError,RuntimeError) as error:
                    return self.respond(400,{'error':str(error)[:500]})
            if self.path in ('/api/news/refresh','/api/news/add'):
                try:
                    from codelaboon import news
                    if self.path.endswith('/refresh'):
                        return self.respond(202,{'refreshing':True,'started':news.refresh_async()})
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=20000:raise ValueError('Invalid news request size')
                    body=json.loads(self.rfile.read(length))
                    if not isinstance(body,dict):raise ValueError('Invalid news request')
                    row=news.add_from_news(body.get('base_url'),body.get('name') or '',body.get('signup_url') or '',body.get('free') is True,body.get('free_models') or [])
                    changed();cli.load_providers();return self.respond(200,{'endpoint':row})
                except (OSError,ValueError,TypeError,AttributeError) as error:
                    return self.respond(400,{'error':str(error)[:300]})
            if self.path.startswith("/api/auth/"):
                provider = self.path[len("/api/auth/") :]
                if provider not in auth_providers:
                    return self.respond(404, {"error": "Unknown sign-in provider"})
                with auth_lock:
                    state = auth_states[provider]
                    if state["status"] != "pending":
                        state.clear();state.update(status="pending",message='Opening provider sign-in. Complete authorization in your browser.')
                        threading.Thread(
                            target=login_job, args=(provider,), daemon=True
                        ).start()
                return self.respond(202, state)
            if self.path != "/api/chat":
                return self.respond(404, {"error": "Not found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1048576:
                    return self.respond(413, {"error": "Conversation is too large"})
                body = json.loads(self.rfile.read(length))
                name = body["provider"]
                messages = body["messages"]
                if not isinstance(messages, list) or not messages or len(messages) > 200 or any(not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant") or not isinstance(m.get("content"), str) for m in messages):
                    raise ValueError()
                model = body["model"]
                if not isinstance(model, str) or not model.strip():
                    raise ValueError()
                if name == free_auto.AUTO_PROVIDER:
                    options = {"temperature": 0.7, "max_tokens": 4096}
                    if model != free_auto.AUTO_MODEL:
                        provider, separator, identifier = model.partition("/")
                        if not separator or not provider or not identifier:
                            raise ValueError()
                        options["route"] = (provider, identifier)
                    try:
                        chosen, reply = free_auto.chat(cli.providers, messages, **options)
                    except ValueError:
                        return self.respond(502, {"error": "No free model answered. Check your connections or retry later."})
                    return self.respond(200, {"reply": reply, "route": f"{chosen.provider}/{chosen.model}"})
                provider = cli.providers[name]
                if getattr(provider, "browser_chat", False) is True:
                    try:
                        reply = provider.chat(model, messages, background=True)
                    except ValueError as error:
                        return self.respond(502, {"error": str(error)})
                    return self.respond(200, {"reply": reply})
                if not provider.validate_api_key():
                    return self.respond(400, {"error": "Configure this provider using codelaboon configure " + body["provider"]})
                endpoint = getattr(provider, "compatible_endpoint", False) is True
                try:
                    reply = provider.chat(model, messages, temperature=0.7, max_tokens=4096)
                except Exception as error:
                    if endpoint:  # So the model list can say what happened.
                        model_health.observe(name, provider, model, model_health.failure(error))
                    raise
                if endpoint:
                    model_health.observe(name, provider, model, "working")
                return self.respond(200, {"reply": reply})
            except (KeyError, ValueError, TypeError):
                return self.respond(400, {"error": "Invalid chat request"})
            except Exception as error:
                return self.respond(502, {"error": provider_failure(error, locals().get("provider")),
                                          "overflow": conversation_too_long(error)})

    return WorkspaceServer(("127.0.0.1", port), Handler)


def serve(port=8765, open_browser=True, start_path='/'):
    server = create_server(port)
    server.access_key = saved_access_key()
    url = f"http://127.0.0.1:{server.server_port}"+start_path
    link = url + ("&" if "?" in url else "?") + "key="
    print(f"codelaboon workspace: {link}{server.access_key} (Ctrl+C to stop)\n"
          "Keep this link private: it gives control of the workspace.", flush=True)
    if open_browser:
        # Other accounts can read a browser's command line, so it gets a key that works once.
        once = secrets.token_urlsafe(32)
        server.one_time_keys.add(once)
        webbrowser.open(link + once)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
