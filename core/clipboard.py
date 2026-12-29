"""
Portapapeles con autoblindaje temporal: copia el texto y lo limpia
automáticamente tras un tiempo configurado.
"""

import tkinter as tk

DEFAULT_TIMEOUT_MS = 30_000


def copy_and_clear(widget: tk.Misc, text: str, timeout_ms: int = DEFAULT_TIMEOUT_MS) -> None:
    """Copia `text` al portapapeles y lo limpia automáticamente tras `timeout_ms`."""
    after_id = getattr(widget, "_clipboard_clear_after", None)
    if after_id is not None:
        try:
            widget.after_cancel(after_id)
        except tk.TclError:
            pass
        widget._clipboard_clear_after = None

    widget.clipboard_clear()
    widget.clipboard_append(text)
    widget.update()  # Asegura que el portapapeles se fija antes de limpiar.
    if timeout_ms > 0:

        def _clear() -> None:
            widget._clipboard_clear_after = None
            try:
                widget.clipboard_clear()
            except tk.TclError:
                pass  # La ventana puede haberse cerrado.

        widget._clipboard_clear_after = widget.after(timeout_ms, _clear)