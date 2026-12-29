"""
Escritura automática (auto-type) al estilo KeePassXC para X11.

- Detecta el contexto leyendo la ventana activa (EWMH `_NET_ACTIVE_WINDOW`).
- Empareja credenciales por contexto (dominio de la URL, título de la entrada).
- Inyecta pulsaciones de teclas con la extensión XTEST (python-xlib), sin
  pasar por el portapapeles y sin herramientas externas.

Limitaciones conocidas:
- Requiere una sesión X11 con la extensión XTEST (no Wayland).
- La detección de "campos" sigue la convención de KeePassXC: se escribe en el
  campo que tiene el foco y la secuencia por defecto asume el orden
  usuario → Tab → contraseña → Enter de los formularios de login estándar.
  Inspeccionar los campos reales de una aplicación externa requeriría
  automatización AT-SPI/específica de plataforma.
- Caracteres fuera del rango Latin-1 (€, emoji, teclas muertas con acentos
  compuestos) se omiten y se reportan en `skipped`.
"""

import re
import shutil
import subprocess
import time
from array import array
from typing import Callable, List, Optional, Tuple

DEFAULT_SEQUENCE = "{USERNAME}{TAB}{PASSWORD}{ENTER}"
DEFAULT_CHAR_DELAY_MS = 50
DEFAULT_COUNTDOWN_SECONDS = 3

# Rango de keysyms considerados "texto escribible" (ASCII + Latin-1).
_TEXT_KEYSYM_MIN = 0x20
_TEXT_KEYSYM_MAX = 0x300


class AutoTypeError(Exception):
    """Error al preparar o ejecutar la escritura automática."""


# -------------------------------------------------------------------- #
# Backend X11
# -------------------------------------------------------------------- #

def backend_available() -> bool:
    """True si hay sesión X11 con la extensión XTEST (necesaria para escribir)."""
    try:
        from Xlib import display

        d = display.Display()
        try:
            return bool(d.has_extension("XTEST"))
        finally:
            d.close()
    except Exception:  # noqa: BLE001 - sin DISPLAY, sin Xlib, etc.
        return False


def active_window_title() -> str:
    """Título de la ventana que tiene el foco según EWMH. '' si no se puede leer."""
    try:
        from Xlib import display, X

        d = display.Display()
        try:
            root = d.screen().root
            prop = root.get_full_property(
                d.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType
            )
            if not prop or not prop.value:
                return ""
            win = d.create_resource_object("window", prop.value[0])
            name = win.get_full_property(
                d.intern_atom("_NET_WM_NAME"), X.AnyPropertyType
            )
            if name and name.value:
                return name.value.decode("utf-8", "ignore").strip()
            legacy = win.get_wm_name()
            return legacy.strip() if isinstance(legacy, str) else ""
        finally:
            d.close()
    except Exception:  # noqa: BLE001
        return ""


def active_window_id() -> Optional[int]:
    """ID de la ventana activa según EWMH (`_NET_ACTIVE_WINDOW`), o None."""
    try:
        from Xlib import display, X

        d = display.Display()
        try:
            root = d.screen().root
            prop = root.get_full_property(
                d.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType
            )
            if not prop or not prop.value:
                return None
            return int(prop.value[0])
        finally:
            d.close()
    except Exception:  # noqa: BLE001
        return None


def restore_focus(window_id: Optional[int]) -> bool:
    """Devuelve el foco de teclado a la ventana `window_id`.

    Activa la ventana vía el gestor de ventanas (wmctrl, si está disponible)
    y fija el foco con XSetInputFocus. Devuelve False si la ventana ya no
    existe o no se pudo restaurar; en ese caso el flujo de cuenta atrás
    seguiría pidiendo al usuario que enfoque el destino a mano.
    """
    if not window_id:
        return False
    try:
        from Xlib import display, X

        d = display.Display()
        try:
            win = d.create_resource_object("window", window_id)
            win.get_attributes()  # valida que la ventana sigue existiendo
            if shutil.which("wmctrl"):
                try:
                    subprocess.run(["wmctrl", "-i", "-a", hex(window_id)],
                                   capture_output=True, timeout=3)
                except Exception:  # noqa: BLE001
                    pass
            win.set_input_focus(X.RevertToParent, X.CurrentTime)
            d.sync()
            return True
        finally:
            d.close()
    except Exception:  # noqa: BLE001 - ventana desaparecida, BadWindow, etc.
        return False


def open_window_titles(exclude: Tuple[str, ...] = ()) -> List[str]:
    """Títulos de las ventanas abiertas (vía `wmctrl`), excluyendo los indicados."""
    if not shutil.which("wmctrl"):
        return []
    try:
        out = subprocess.run(
            ["wmctrl", "-l"], capture_output=True, text=True, timeout=3
        )
    except Exception:  # noqa: BLE001
        return []
    excl = {t.lower() for t in exclude}
    titles: List[str] = []
    seen = set()
    for line in out.stdout.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        title = parts[4].strip()
        if title and title.lower() not in excl and title not in seen:
            seen.add(title)
            titles.append(title)
    return titles


# -------------------------------------------------------------------- #
# Detección de credenciales relacionadas con el contexto
# -------------------------------------------------------------------- #

_NON_ALNUM_RE = re.compile(r"[^0-9a-záéíóúñü]+")
# Palabras típicas de títulos de ventana que no aportan contexto útil.
_WINDOW_NOISE = {
    "google", "chrome", "chromium", "firefox", "brave", "edge", "safari",
    "opera", "ventana", "nova", "pestana", "mozilla",
}


def _tokens(text: str) -> set:
    return {t for t in _NON_ALNUM_RE.split(text.lower()) if len(t) >= 2}


def domain_of(url: str) -> str:
    """Dominio simplificado de una URL ('https://www.github.com/x' → 'github.com')."""
    if not url:
        return ""
    u = url.lower().strip()
    for scheme in ("https://", "http://"):
        if u.startswith(scheme):
            u = u[len(scheme):]
    u = u.split("/")[0].split("@")[-1]
    if u.startswith("www."):
        u = u[4:]
    return u


def score_entry(entry, context_title: str) -> int:
    """Puntuación de coincidencia entre una entrada y el título de la ventana activa."""
    if not context_title:
        return 0
    ctx = context_title.lower()
    score = 0
    dom = domain_of(entry.url)
    if dom and dom in ctx:
        score += 6
    title_norm = (entry.title or "").lower().strip()
    if title_norm and title_norm in ctx:
        score += 4
    ctx_tokens = _tokens(context_title) - _WINDOW_NOISE
    entry_tokens = _tokens(entry.title or "")
    score += 2 * len(ctx_tokens & entry_tokens)
    if entry.username and entry.username.lower() in ctx:
        score += 1
    return score


def match_entries(entries, context_title: str) -> list:
    """Entradas ordenadas por relevancia respecto al contexto (y alfabético como desempate)."""
    return sorted(
        entries,
        key=lambda e: (-score_entry(e,context_title), e.title.lower()),
    )


# -------------------------------------------------------------------- #
# Secuencia de teclas
# -------------------------------------------------------------------- #

_TOKEN_RE = re.compile(r"\{([^{}]*)\}")


def parse_sequence(
    sequence: str, username: str = "", password: str = ""
) -> List[Tuple[str, object]]:
    """
    Convierte una secuencia estilo KeePassXC en segmentos.

    Tokens soportados: {USERNAME}, {PASSWORD}, {TAB}, {ENTER}, {SLEEP:ms}.
    Devuelve lista de ("text", str) | ("key", keysym) | ("sleep", segundos).
    """
    from Xlib import XK

    if not sequence or not sequence.strip():
        raise AutoTypeError("La secuencia está vacía.")

    segments: List[Tuple[str, object]] = []
    pos = 0
    for m in _TOKEN_RE.finditer(sequence):
        if m.start() > pos:
            segments.append(("text", sequence[pos:m.start()]))
        name, _, arg = m.group(1).strip().upper().partition(":")
        if name == "USERNAME":
            segments.append(("text", username or ""))
        elif name == "PASSWORD":
            segments.append(("text", password or ""))
        elif name == "TAB":
            segments.append(("key", XK.XK_Tab))
        elif name in ("ENTER", "RETURN"):
            segments.append(("key", XK.XK_Return))
        elif name == "SLEEP":
            try:
                ms = int(arg)
            except ValueError:
                raise AutoTypeError(
                    f"Token {{SLEEP:...}} inválido: se esperaba milisegundos ({arg!r})."
                ) from None
            segments.append(("sleep", ms / 1000.0))
        else:
            raise AutoTypeError(
                f"Token desconocido: {{{name}}}. "
                "Soportados: USERNAME, PASSWORD, TAB, ENTER, SLEEP:ms."
            )
        pos = m.end()
    if pos < len(sequence):
        segments.append(("text", sequence[pos:]))

    # Fusiona segmentos de texto adyacentes.
    merged: List[Tuple[str, object]] = []
    for kind, value in segments:
        if kind == "text" and merged and merged[-1][0] == "text":
            merged[-1] = ("text", merged[-1][1] + value)
        else:
            merged.append((kind, value))
    return merged


def build_keymap_table(d, max_keycode: int = 255) -> dict:
    """
    Tabla inversa del teclado: codepoint → (keycode, nivel).

    Niveles: 0 = normal, 1 = Shift, 2 = AltGr, 3 = Shift+AltGr.
    """
    table: dict = {}
    for kc in range(8, max_keycode + 1):
        try:
            groups = d.get_keyboard_mapping(kc, 1)
        except Exception:  # noqa: BLE001 - keycode fuera de rango, etc.
            continue
        if not groups:
            continue
        # python-xlib devuelve la lista de keysyms como list o array.array
        # según el servidor; un escalar indicaría formato plano.
        first = groups[0]
        if isinstance(first, (list, tuple, array)):
            levels = first
        else:
            levels = groups
        for level, keysym in enumerate(levels):
            if level > 3:
                continue  # grupos 2+ (CapsLock/Multi_key) sin soporte
            if _TEXT_KEYSYM_MIN <= keysym < _TEXT_KEYSYM_MAX and keysym not in table:
                table[keysym] = (kc, level)
    return table


def type_sequence(
    sequence: str,
    username: str = "",
    password: str = "",
    char_delay_ms: int = DEFAULT_CHAR_DELAY_MS,
    display_factory: Optional[Callable] = None,
) -> dict:
    """
    Escribe la secuencia en la ventana que tenga el foco (XTEST).

    Devuelve {"typed": n, "skipped": [chars...]}.
    `display_factory` permite inyectar un Display falso en tests.
    """
    try:
        from Xlib import display as xdisplay, X
        from Xlib.ext import xtest
    except ImportError as exc:  # pragma: no cover
        raise AutoTypeError(
            "python-xlib no está disponible; no se puede inyectar teclado."
        ) from exc

    segments = parse_sequence(sequence, username, password)

    factory = display_factory or xdisplay.Display
    try:
        d = factory()
    except Exception as exc:  # noqa: BLE001
        raise AutoTypeError(f"No se pudo conectar al servidor X: {exc}") from exc

    typed = 0
    skipped: List[str] = []
    try:
        if hasattr(d, "fake_input"):
            fake = d.fake_input
        else:  # pragma: no cover - fallback defensivo
            def fake(event_type, detail=0):
                xtest.fake_input(d, event_type, detail)

        table = build_keymap_table(d)
        from Xlib import XK

        shift_kc = d.keysym_to_keycode(XK.XK_Shift_L)
        altgr_keysym = getattr(XK, "XK_ISO_Level3_Shift", XK.XK_Mode_switch)
        alt_kc = d.keysym_to_keycode(altgr_keysym)
        delay = max(0, char_delay_ms) / 1000.0

        for kind, value in segments:
            if kind == "sleep":
                time.sleep(value)
                continue
            if kind == "key":
                kc = d.keysym_to_keycode(value)
                if kc is None:
                    skipped.append(f"keysym {hex(value)}")
                    continue
                fake(X.KeyPress, kc)
                fake(X.KeyRelease, kc)
                d.sync()
                continue
            for ch in value:
                hit = table.get(ord(ch))
                if hit is None:
                    skipped.append(ch)
                    continue
                kc, level = hit
                pressed_mods: List[int] = []
                if level in (1, 3) and shift_kc:
                    fake(X.KeyPress, shift_kc)
                    pressed_mods.append(shift_kc)
                if level in (2, 3) and alt_kc:
                    fake(X.KeyPress, alt_kc)
                    pressed_mods.append(alt_kc)
                fake(X.KeyPress, kc)
                fake(X.KeyRelease, kc)
                for mod in reversed(pressed_mods):
                    fake(X.KeyRelease, mod)
                d.sync()
                typed += 1
                if delay:
                    time.sleep(delay)
    finally:
        try:
            d.close()
        except Exception:  # noqa: BLE001
            pass

    return {"typed": typed, "skipped": skipped}