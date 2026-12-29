"""
Diálogo de preferencias de Crypton Creds.

Secciones: idioma, seguridad (bloqueo por inactividad), portapapeles
(limpieza automática), generador de contraseñas (criterios por defecto) y
API local (arranque automático). Los cambios se guardan en la configuración
persistente (`core.config`) y el diálogo deja el resultado en `self.saved`;
si el idioma cambió, `self.language_changed` indica que la ventana principal
debe reconstruirse al instante.
"""

import tkinter as tk
from tkinter import messagebox, ttk

from core import config
from i18n import SUPPORTED_LANGUAGES, get_language, t

from .theme import apply_theme

LOCK_MIN_MINUTES = 1
LOCK_MAX_MINUTES = 120
CLIP_MIN_SECONDS = 0
CLIP_MAX_SECONDS = 600
GEN_MIN_LENGTH = 6
GEN_MAX_LENGTH = 64


class SettingsDialog(tk.Toplevel):
    """Preferencias de la aplicación; resultado en `self.saved`."""

    def __init__(self, parent):
        super().__init__(parent)
        apply_theme(self)
        self.title(t("settings.title"))
        self.resizable(False, False)
        self.transient(parent)
        self.saved = False
        self.language_changed = False

        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)

        row = self._build_language(body, 0)
        row = self._build_security(body, row)
        row = self._build_clipboard(body, row)
        row = self._build_generator(body, row)
        row = self._build_api(body, row)

        buttons = ttk.Frame(body)
        buttons.grid(row=row, column=0, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text=t("common.save"), command=self._save).pack(side="left", padx=3)
        ttk.Button(buttons, text=t("common.cancel"), style="Secondary.TButton",
                   command=self.destroy).pack(side="left", padx=3)

    # ----- Secciones ------------------------------------------------------

    def _build_language(self, body: ttk.Frame, row: int) -> int:
        frame = ttk.Labelframe(body, text=t("settings.language"), padding=8)
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(frame, text=t("settings.language_label")).grid(
            row=0, column=0, sticky="w")
        self._lang_name_to_code = {v: k for k, v in SUPPORTED_LANGUAGES.items()}
        self.language_var = tk.StringVar(
            value=SUPPORTED_LANGUAGES.get(get_language(), get_language()))
        ttk.Combobox(frame, textvariable=self.language_var, width=20, state="readonly",
                     values=list(SUPPORTED_LANGUAGES.values()),
                     ).grid(row=0, column=1, sticky="w", padx=(8, 0))
        ttk.Label(frame, text=t("settings.language_note"),
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=2,
                                             sticky="w", pady=(6, 0))
        return row + 1

    def _build_security(self, body: ttk.Frame, row: int) -> int:
        frame = ttk.Labelframe(body, text=t("settings.security"), padding=8)
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        self.lock_enabled = tk.BooleanVar(
            value=config.get_setting("lock_timeout_minutes") > 0)
        ttk.Checkbutton(frame, text=t("settings.lock_enabled"),
                        variable=self.lock_enabled).grid(row=0, column=0,
                                                         columnspan=3, sticky="w")
        ttk.Label(frame, text=t("settings.lock_minutes")).grid(
            row=1, column=0, sticky="w", padx=(16, 6))
        minutes = config.get_setting("lock_timeout_minutes") or LOCK_MIN_MINUTES
        self.lock_minutes = tk.IntVar(
            value=max(LOCK_MIN_MINUTES, min(LOCK_MAX_MINUTES, minutes)))
        ttk.Spinbox(frame, from_=LOCK_MIN_MINUTES, to=LOCK_MAX_MINUTES,
                    textvariable=self.lock_minutes, width=6).grid(
            row=1, column=1, sticky="w")
        ttk.Label(frame, text=t("settings.lock_hint", min=LOCK_MIN_MINUTES,
                                max=LOCK_MAX_MINUTES),
                  style="Muted.TLabel").grid(
            row=1, column=2, sticky="w", padx=(8, 0))
        return row + 1

    def _build_clipboard(self, body: ttk.Frame, row: int) -> int:
        frame = ttk.Labelframe(body, text=t("settings.clipboard"), padding=8)
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(frame, text=t("settings.clipboard_label")).grid(
            row=0, column=0, sticky="w")
        seconds = config.get_setting("clipboard_clear_seconds")
        if seconds is None:
            seconds = 30
        self.clip_seconds = tk.IntVar(
            value=max(CLIP_MIN_SECONDS, min(CLIP_MAX_SECONDS, int(seconds)))
        )
        ttk.Spinbox(frame, from_=CLIP_MIN_SECONDS, to=CLIP_MAX_SECONDS,
                    textvariable=self.clip_seconds, width=6).grid(
            row=0, column=1, sticky="w", padx=(6, 0))
        ttk.Label(frame, text=t("settings.clipboard_hint", min=CLIP_MIN_SECONDS,
                                max=CLIP_MAX_SECONDS),
                  style="Muted.TLabel").grid(row=0, column=2, sticky="w",
                                             padx=(8, 0))
        return row + 1

    def _build_generator(self, body: ttk.Frame, row: int) -> int:
        frame = ttk.Labelframe(body, text=t("dialog.generator.title"), padding=8)
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(frame, text=t("dialog.generator.length")).grid(row=0, column=0, sticky="w")
        self.gen_length = tk.IntVar(
            value=max(GEN_MIN_LENGTH, min(GEN_MAX_LENGTH,
                                          config.get_setting("gen_length"))))
        ttk.Spinbox(frame, from_=GEN_MIN_LENGTH, to=GEN_MAX_LENGTH,
                    textvariable=self.gen_length, width=6).grid(
            row=0, column=1, sticky="w", padx=(6, 0))
        flags = [
            ("gen_uppercase", t("dialog.generator.opt_upper")),
            ("gen_lowercase", t("dialog.generator.opt_lower")),
            ("gen_digits", t("dialog.generator.opt_digits")),
            ("gen_symbols", t("dialog.generator.opt_symbols")),
            ("gen_avoid_ambiguous", t("dialog.generator.opt_avoid")),
            ("gen_require_every_set", t("dialog.generator.opt_require")),
        ]
        self.gen_flags: dict = {}
        for i, (key, label) in enumerate(flags, start=1):
            var = tk.BooleanVar(value=bool(config.get_setting(key)))
            self.gen_flags[key] = var
            ttk.Checkbutton(frame, text=label, variable=var).grid(
                row=i, column=0, columnspan=3, sticky="w")
        return row + 1

    def _build_api(self, body: ttk.Frame, row: int) -> int:
        frame = ttk.Labelframe(body, text=t("settings.api"), padding=8)
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 8))
        self.api_autostart = tk.BooleanVar(
            value=bool(config.get_setting("api_autostart")))
        ttk.Checkbutton(
            frame, text=t("settings.api_autostart"),
            variable=self.api_autostart).grid(row=0, column=0, sticky="w")
        ttk.Label(frame, text=t("settings.api_note"),
                  style="Muted.TLabel").grid(row=1, column=0, sticky="w")
        return row + 1

    # ----- Guardado -------------------------------------------------------

    def _save(self) -> None:
        try:
            minutes = self.lock_minutes.get()
            seconds = self.clip_seconds.get()
            length = self.gen_length.get()
        except tk.TclError:
            messagebox.showerror(t("settings.title"),
                                 t("settings.err_numeric"),
                                 parent=self)
            return

        if not self.lock_enabled.get():
            minutes = 0  # 0 = bloqueo por inactividad desactivado
        elif not LOCK_MIN_MINUTES <= minutes <= LOCK_MAX_MINUTES:
            messagebox.showerror(
                t("settings.title"),
                t("settings.err_lock_range", min=LOCK_MIN_MINUTES,
                  max=LOCK_MAX_MINUTES),
                parent=self)
            return
        if not CLIP_MIN_SECONDS <= seconds <= CLIP_MAX_SECONDS:
            messagebox.showerror(
                t("settings.title"),
                t("settings.err_clip_range", min=CLIP_MIN_SECONDS,
                  max=CLIP_MAX_SECONDS),
                parent=self)
            return
        if not GEN_MIN_LENGTH <= length <= GEN_MAX_LENGTH:
            messagebox.showerror(
                t("settings.title"),
                t("settings.err_gen_range", min=GEN_MIN_LENGTH,
                  max=GEN_MAX_LENGTH),
                parent=self)
            return

        new_language = self._lang_name_to_code.get(
            self.language_var.get(), get_language())
        self.language_changed = new_language != get_language()
        config.set_settings({
            "lock_timeout_minutes": minutes,
            "clipboard_clear_seconds": seconds,
            "gen_length": length,
            "api_autostart": self.api_autostart.get(),
            "language": new_language,
            **{key: var.get() for key, var in self.gen_flags.items()},
        })
        self.saved = True
        self.destroy()