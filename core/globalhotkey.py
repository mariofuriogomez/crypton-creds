"""
Hotkey global de X11 mediante XGrabKey.

Permite que una combinación (p. ej. Ctrl+Shift+E) dispare una acción aunque
la ventana de la aplicación no tenga el foco (minimizada o tras otra ventana).
La escucha de eventos corre en un hilo aparte; los disparos se encolan y el
hilo principal (Tkinter) los procesa llamando a `pump()` periódicamente,
porque Tkinter no es thread-safe.
"""

import queue
import select
import sys
import threading
import time
from typing import Callable, Optional

# Máscaras de modificadores del protocolo X11 (constantes estables).
# LockMask = Bloq Mayús, Mod2Mask = CapsLock, Mod5Mask = NumLock: se hace
# grab de la combinación con cada variante para que funcione siempre.
_LOCK_VARIANTS = (0x00, 0x02, 0x10, 0x80)


class GlobalHotkey:
    """Combination de teclas global en la raíz de la pantalla X.

    `keysym_name`: nombre del keysym de Xlib (p. ej. 'XK_e').
    `modifiers`: máscara X (p. ej. ControlMask | ShiftMask).
    `callback`: función a invocar; se ejecuta en el hilo que llama a `pump()`.
    """

    def __init__(self, keysym_name: str, modifiers: int, callback: Callable[[], None]):
        self.keysym_name = keysym_name
        self.modifiers = modifiers
        self.callback = callback
        self._queue: "queue.Queue[int]" = queue.Queue()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._display = None
        self._root = None
        self._keycode: Optional[int] = None
        self._grabbed: list = []

    # ------------------------------------------------------------------ #
    # Ciclo de vida
    # ------------------------------------------------------------------ #

    def start(self) -> bool:
        """Hace el grab y lanza el hilo oyente. False si no se pudo.

        Es idempotente: si ya hay un grab activo, devuelve True. Permite
        reintentar tras un conflicto inicial (p. ej. otra instancia de la app
        arrancando a la vez y ocupando temporalmente la combinación).
        """
        if self._display is not None:
            return True
        try:
            from Xlib import display, XK, X
        except ImportError:
            return False
        try:
            d = display.Display()
        except Exception:  # noqa: BLE001 - sin DISPLAY, sin socket, etc.
            return False
        keysym = getattr(XK, self.keysym_name, None)
        keycode = d.keysym_to_keycode(keysym) if keysym is not None else None
        if not keycode:
            d.close()
            return False
        root = d.screen().root
        # GrabKey es una petición asíncrona: el BadAccess por conflicto con
        # otro cliente llega después, así que se drena la conexión y se
        # recogen los errores de protocolo con un handler propio.
        errors: list = []
        # El handler de errores de python-xlib recibe (error, request) y su
        # valor devuelto indica que el error ya fue gestionado.
        d.set_error_handler(lambda err, _req: errors.append(err) or 0)
        try:
            for extra in _LOCK_VARIANTS:
                root.grab_key(keycode, self.modifiers | extra, True,
                              X.GrabModeAsync, X.GrabModeAsync)
                self._grabbed.append(self.modifiers | extra)
            root.change_attributes(event_mask=X.KeyPressMask)
        except Exception:  # noqa: BLE001 - fallo síncrono del grab
            self._unggrab(d, root)
            return False
        d.sync()
        deadline = time.time() + 0.3
        while time.time() < deadline and not errors:
            if d.pending_events():
                try:
                    d.next_event()
                except Exception:  # noqa: BLE001
                    pass
            else:
                time.sleep(0.05)
        if errors:
            self._unggrab(d, root)
            return False
        self._display, self._root, self._keycode = d, root, keycode
        self._thread = threading.Thread(target=self._listen, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        """Libera el grab y termina el hilo oyente."""
        self._stop.set()
        if self._display is not None:
            self._unggrab(self._display, self._root)
            try:
                self._display.close()
            except Exception:  # noqa: BLE001
                pass
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

    def _unggrab(self, d, root) -> None:
        for mod in self._grabbed:
            try:
                root.ungrab_key(self._keycode, mod)
            except Exception:  # noqa: BLE001
                pass
        self._grabbed = []
        try:
            d.close()
        except Exception:  # noqa: BLE001
            pass
        self._display = None

    # ------------------------------------------------------------------ #
    # Escucha y despacho
    # ------------------------------------------------------------------ #

    def _listen(self) -> None:
        """Hilo oyente: bloquea en el fd de X y encola los disparos."""
        try:
            self._listen_loop()
        except Exception as exc:  # noqa: BLE001 - no morir en silencio
            print(f"[crypton-creds] Hilo oyente del hotkey terminado: {exc}",
                  file=sys.stderr)

    def _listen_loop(self) -> None:
        d = self._display
        keycode = self._keycode
        need = self.modifiers
        try:
            from Xlib import X
        except ImportError:  # pragma: no cover
            return
        try:
            fd = d.fileno()
        except Exception:  # noqa: BLE001
            return
        while not self._stop.is_set():
            try:
                readable, _, _ = select.select([fd], [], [], 0.2)
            except Exception:  # noqa: BLE001 - fd cerrado al parar
                break
            if not readable:
                continue
            try:
                while d.pending_events():
                    event = d.next_event()
                    if (event.type == X.KeyPress
                            and getattr(event, "detail", None) == keycode
                            and (getattr(event, "state", 0) & need) == need):
                        self._queue.put(1)
            except Exception:  # noqa: BLE001 - error de protocolo: seguir
                if self._stop.is_set():
                    break
                continue

    def pump(self) -> None:
        """Ejecuta los disparos pendientes. Llamar desde el hilo de Tk."""
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                self.callback()
            except Exception as exc:  # noqa: BLE001 - un fallo no mata el pump
                print(f"[crypton-creds] Error en el callback del hotkey: {exc}",
                      file=sys.stderr)