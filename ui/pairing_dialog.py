"""
Diálogo de emparejamiento: aprobación de una app local que quiere la API.

Se muestra cuando el servidor API recibe una petición de emparejamiento;
si se aprueba, la app recibirá un token de acceso. Se rechaza solo
(expirando el diálogo) si el usuario no responde.
"""

import tkinter as tk
from tkinter import ttk

from i18n import t

from .theme import apply_theme

APP_TITLE = "Crypton Creds"
AUTO_REJECT_SECONDS = 60


class PairingDialog(tk.Toplevel):
    """Pide aprobar/rechazar una app. Resultado en `self.approved` (bool)."""

    def __init__(self, parent, client_name: str):
        super().__init__(parent)
        apply_theme(self)
        self.title(t("pairing.title"))
        self.resizable(False, False)
        self.transient(parent)
        self.approved = False

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)

        ttk.Label(body, text=t("pairing.request_title"),
                  font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        ttk.Label(
            body,
            text=t("pairing.body", name=client_name, app=APP_TITLE),
            wraplength=380, justify="left",
        ).pack(pady=(8, 14))

        buttons = ttk.Frame(body)
        buttons.pack(fill="x")
        ttk.Button(buttons, text=t("pairing.reject"), style="Secondary.TButton",
                   command=self._reject).pack(side="right", padx=(6, 0))
        ttk.Button(buttons, text=t("pairing.approve"), command=self._approve).pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self._reject)
        self.after(AUTO_REJECT_SECONDS * 1000, self._timeout)
        self.grab_set()

    def _approve(self) -> None:
        self.approved = True
        self.destroy()

    def _reject(self) -> None:
        self.destroy()

    def _timeout(self) -> None:
        # Sin respuesta del usuario: se rechaza por seguridad.
        if self.winfo_exists():
            self._reject()