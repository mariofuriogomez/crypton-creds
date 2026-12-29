"""
API local de Crypton Creds.

Servidor HTTP mínimo (solo stdlib) que escucha exclusivamente en 127.0.0.1
con puerto aleatorio y expone operaciones de alcance limitado del vault a
otras apps locales:

- POST /pair         -> aprobación manual en la GUI; devuelve un token
- POST /search       -> resumen de entradas (sin contraseñas)
- GET  /entry/<id>   -> credencial completa de una entrada
- POST /generate     -> contraseña generada con criterios
- GET  /status       -> estado del servidor
- GET  /clients      -> apps emparejadas
- POST /revoke       -> la app retira su propio token

Seguridad:
- Bind solo a 127.0.0.1; nada accesible desde la red.
- Emparejamiento con aprobación manual y tokens aleatorios (secrets)
  comparados en tiempo constante (hmac.compare_digest).
- Sin cabeceras CORS: los navegadores no pueden leer las respuestas.
- Verificación del encabezado Host (defensa contra DNS rebinding).
- Sin escritura, autotype, portapapeles ni CSV: solo lectura y generación.
- Rate limit por token y tamaño máximo de petición.
- Los tokens y el servidor mueren al bloquear o salir de la app.

Tkinter no es thread-safe: las peticiones se encolan y el hilo de la GUI
las procesa en `pump_tasks()`.
"""

import hmac
import json
import os
import queue
import secrets
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from .generator import GeneratorOptions, generate, strength_label
from .vault import Vault

HOST = "127.0.0.1"
MAX_BODY_BYTES = 4096
MAX_CLIENTS = 8
TASK_TIMEOUT_SECONDS = 90     # espera a la aprobación del diálogo de emparejamiento
RATE_LIMIT = 60               # peticiones por ventana deslizante...
RATE_WINDOW_SECONDS = 60


class _Task:
    """Una petición encolada: la GUI rellena result/error y avisa con `done`."""

    def __init__(self, kind: str, params: dict):
        self.kind = kind
        self.params = params
        self.result: Optional[dict] = None
        self.error: Optional[tuple] = None  # (status, mensaje)
        self.done = threading.Event()


def _build_options(params: dict) -> GeneratorOptions:
    """Valida y limita los criterios del generador recibidos por la API."""
    defaults = GeneratorOptions()
    length = params.get("length", defaults.length)
    if isinstance(length, bool) or not isinstance(length, int):
        raise ValueError("length debe ser un entero.")
    length = max(6, min(64, length))
    kwargs = {"length": length}
    for key in ("uppercase", "lowercase", "digits", "symbols",
                "avoid_ambiguous", "require_every_set"):
        value = params.get(key)
        if value is not None:
            if not isinstance(value, bool):
                raise ValueError(f"{key} debe ser booleano.")
            kwargs[key] = value
    return GeneratorOptions(**kwargs)


def _api_info_path() -> Path:
    """Ruta del fichero de descubrimiento (puerto + pid) para clientes locales."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return Path(base) / "crypton-creds" / "api.json"


class ApiServer:
    """Servidor de la API local; se controla desde la GUI (hilo de Tk)."""

    def __init__(self, vault: Vault, on_pair_request: Callable[[str], bool]):
        self.vault = vault
        self.on_pair_request = on_pair_request
        self.clients: dict[str, dict] = {}   # token -> {"name", "created"}
        self._lock = threading.Lock()
        self._requests: dict[str, deque] = {}
        self._tasks: "queue.Queue[_Task]" = queue.Queue()
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.port: Optional[int] = None

    # -- ciclo de vida ----------------------------------------------------

    def start(self) -> int:
        """Arranca el servidor en 127.0.0.1 con puerto aleatorio. Devuelve el puerto."""
        self._httpd = ThreadingHTTPServer((HOST, 0), _ApiHandler)
        self._httpd.api = self
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever,
                                        daemon=True, name="crypton-creds-api")
        self._thread.start()
        self._write_discovery()
        print(f"[crypton-creds][api] escuchando en http://{HOST}:{self.port}",
              file=sys.stderr)
        return self.port

    def stop(self) -> None:
        """Detiene el servidor, olvida los tokens y borra el fichero de descubrimiento."""
        with self._lock:
            self.clients.clear()
            self._requests.clear()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self.port = None
        self._remove_discovery()
        print("[crypton-creds][api] servidor detenido.", file=sys.stderr)

    # -- descubrimiento ----------------------------------------------------

    def _write_discovery(self) -> None:
        try:
            path = _api_info_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"port": self.port, "pid": os.getpid()}, fh)
            os.chmod(path, 0o600)
        except OSError:
            pass  # el descubrimiento es best-effort; el servidor funciona igual

    def _remove_discovery(self) -> None:
        try:
            _api_info_path().unlink()
        except OSError:
            pass

    # -- tareas encoladas (se ejecutan en el hilo de Tk) ---------------------

    def run_task(self, kind: str, params: dict) -> tuple:
        """Encola una petición y espera (en el hilo HTTP) el resultado de la GUI."""
        task = _Task(kind, params)
        self._tasks.put(task)
        if not task.done.wait(TASK_TIMEOUT_SECONDS):
            return 504, {"error": "La interfaz no respondió a tiempo."}
        if task.error is not None:
            return task.error
        return 200, task.result or {}

    def pump_tasks(self) -> None:
        """Procesa las peticiones encoladas. Debe llamarse desde el hilo de Tk."""
        while True:
            try:
                task = self._tasks.get_nowait()
            except queue.Empty:
                return
            self._execute(task)

    def _execute(self, task: _Task) -> None:
        try:
            if task.kind == "pair":
                self._handle_pair(task)
            elif self.vault.is_locked:
                task.error = (503, "La base de datos está bloqueada.")
            elif task.kind == "search":
                self._handle_search(task)
            elif task.kind == "entry":
                self._handle_entry(task)
            elif task.kind == "generate":
                self._handle_generate(task)
            else:
                task.error = (400, "Operación no permitida.")
        except Exception as exc:  # noqa: BLE001 - ningún fallo debe matar el pump
            task.error = (500, f"Error interno: {exc}")
        finally:
            task.done.set()

    def _handle_pair(self, task: _Task) -> None:
        name = task.params["name"]
        if not self.on_pair_request(task):
            task.error = (403, "Emparejamiento rechazado por el usuario.")
            return
        with self._lock:
            if len(self.clients) >= MAX_CLIENTS:
                task.error = (
                    409,
                    f"Máximo de {MAX_CLIENTS} apps emparejadas; retira una primero.",
                )
                return
            token = secrets.token_urlsafe(32)
            self.clients[token] = {"name": name, "created": time.time()}
        task.result = {
            "token": token,
            "client_name": name,
            "message": "Guarda el token: se usa en la cabecera X-API-Token.",
        }

    def _handle_search(self, task: _Task) -> None:
        entries = self.vault.search(task.params.get("query", ""))
        task.result = {
            "entries": [
                {
                    "id": e.id,
                    "title": e.title,
                    "username": e.username,
                    "url": e.url,
                    "group": self.vault.group_path(e.group_id) if e.group_id else None,
                }
                for e in entries
            ]
        }

    def _handle_entry(self, task: _Task) -> None:
        entry = self.vault.get_entry(task.params.get("id", ""))
        if entry is None:
            task.error = (404, "Entrada no encontrada.")
            return
        task.result = {
            "id": entry.id,
            "group": self.vault.group_path(entry.group_id) if entry.group_id else None,
            "title": entry.title,
            "username": entry.username,
            "password": entry.password,
            "url": entry.url,
            "notes": entry.notes,
            "updated": entry.updated,
            "strength": strength_label(entry.password),
        }

    def _handle_generate(self, task: _Task) -> None:
        try:
            options = _build_options(task.params)
        except ValueError as exc:
            task.error = (400, str(exc))
            return
        password = generate(options)
        task.result = {"password": password, "strength": strength_label(password)}

    # -- utilidades para el handler -----------------------------------------

    def status_payload(self) -> dict:
        return {
            "locked": self.vault.is_locked,
            "paired_clients": len(self.clients),
            "port": self.port,
        }

    def client_names(self) -> list:
        with self._lock:
            return [info["name"] for info in self.clients.values()]

    def rate_limited(self, token: str) -> bool:
        """True si el token superó el rate limit (ventana deslizante simple)."""
        now = time.time()
        with self._lock:
            stamps = self._requests.setdefault(token, deque())
            while stamps and stamps[0] < now - RATE_WINDOW_SECONDS:
                stamps.popleft()
            if len(stamps) >= RATE_LIMIT:
                return True
            stamps.append(now)
            return False


class _ApiHandler(BaseHTTPRequestHandler):
    """Handler HTTP; el servidor real se alcanza vía `self.server.api`."""

    server_version = "CryptonCredsAPI/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args) -> None:
        pass  # silencia el log por defecto (podría filtrar datos de la petición)

    # -- utilidades ---------------------------------------------------------

    def _audit(self, status: int, path: str) -> None:
        print(f"[crypton-creds][api] {self.command} {path} -> {status}",
              file=sys.stderr)

    def _host_ok(self) -> bool:
        """Defensa contra DNS rebinding: solo Host localhost/127.0.0.1."""
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in ("127.0.0.1", "localhost", "")

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        # Sin cabeceras CORS a propósito: los navegadores no pueden leer la respuesta.
        self.end_headers()
        self.wfile.write(body)
        self._audit(status, urlparse(self.path).path)

    def _read_json(self) -> Optional[dict]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY_BYTES:
            self._send(413, {"error": "Cuerpo demasiado grande."})
            return None
        try:
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"error": "JSON no válido."})
            return None
        if not isinstance(data, dict):
            self._send(400, {"error": "Se esperaba un objeto JSON."})
            return None
        return data

    def _authenticate(self) -> Optional[str]:
        """Valida X-API-Token; devuelve el token válido o None (ya respondió)."""
        api = self.server.api
        token = self.headers.get("X-API-Token") or ""
        if not token:
            self._send(401, {"error": "Falta la cabecera X-API-Token."})
            return None
        for known in list(api.clients.keys()):
            if hmac.compare_digest(token, known):
                if api.rate_limited(known):
                    self._send(429, {"error": "Demasiadas peticiones."})
                    return None
                return known
        self._send(401, {"error": "Token no válido."})
        return None

    def _require_unlocked(self) -> bool:
        if self.server.api.vault.is_locked:
            self._send(503, {"error": "La base de datos está bloqueada."})
            return False
        return True

    # -- rutas ----------------------------------------------------------------

    def do_GET(self) -> None:
        try:
            if not self._host_ok():
                self._send(403, {"error": "Host no reconocido."})
                return
            path = urlparse(self.path).path
            if path == "/status":
                self._send(200, self.server.api.status_payload())
                return
            if path == "/clients":
                if self._authenticate() and self._require_unlocked():
                    self._send(200, {"clients": self.server.api.client_names()})
                return
            if path.startswith("/entry/"):
                entry_id = path[len("/entry/"):]
                if self._authenticate() and self._require_unlocked():
                    status, payload = self.server.api.run_task(
                        "entry", {"id": entry_id})
                    self._send(status, payload)
                return
            self._send(404, {"error": "Endpoint no encontrado."})
        except Exception as exc:  # noqa: BLE001 - ningún fallo debe matar el hilo
            self._send(500, {"error": f"Error interno: {exc}"})

    def do_POST(self) -> None:
        try:
            if not self._host_ok():
                self._send(403, {"error": "Host no reconocido."})
                return
            path = urlparse(self.path).path
            if path == "/pair":
                data = self._read_json()
                if data is None:
                    return
                name = str(data.get("client_name") or "").strip()[:64]
                if not name:
                    self._send(400, {"error": "Falta client_name."})
                    return
                status, payload = self.server.api.run_task(
                    "pair", {"name": name})
                self._send(status, payload)
                return
            if path == "/search":
                data = self._read_json()
                if data is None or not self._authenticate():
                    return
                if not self._require_unlocked():
                    return
                query = str(data.get("query") or "")[:256]
                status, payload = self.server.api.run_task(
                    "search", {"query": query})
                self._send(status, payload)
                return
            if path == "/generate":
                data = self._read_json()
                if data is None or not self._authenticate():
                    return
                if not self._require_unlocked():
                    return
                status, payload = self.server.api.run_task("generate", data)
                self._send(status, payload)
                return
            if path == "/revoke":
                token = self._authenticate()
                if token is None:
                    return
                with self.server.api._lock:
                    self.server.api.clients.pop(token, None)
                self._send(200, {"revoked": True})
                return
            self._send(404, {"error": "Endpoint no encontrado."})
        except Exception as exc:  # noqa: BLE001 - ningún fallo debe matar el hilo
            self._send(500, {"error": f"Error interno: {exc}"})