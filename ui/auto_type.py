"""
Ventana de escritura automática (auto-type) al estilo KeePassXC.

Se abre con la combinación global Ctrl+Shift+E (aunque la ventana de la
aplicación no tenga el foco) o desde el menú/botón de la app: permite elegir
la credencial relacionada con el contexto (ventana destino) y, tras una
cuenta atrás, recupera el foco de la ventana previa a la invocación y escribe
usuario → Tab → contraseña → Enter en sus campos.
"""

import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from core import autotype
from core.autotype import (
    DEFAULT_CHAR_DELAY_MS,
    DEFAULT_COUNTDOWN_SECONDS,
    DEFAULT_SEQUENCE,
)

from i18n import t

from .theme import apply_theme


class AutoTypeWindow(tk.Toplevel):
    """Diálogo de selección + ejecución de la escritura automática."""

    def __init__(self, root, vault, app_title="Crypton Creds",
                 preselected=None, on_status=None, type_fn=None,
                 focus_target=None):
        super().__init__(root)
        apply_theme(self)
        self.vault = vault
        self._focus_target = focus_target  # ID de ventana donde devolver el foco
        self.on_status = on_status or (lambda _msg: None)
        self._type_fn = type_fn or autotype.type_sequence
        self.result_entry = None
        self._preselect_id = preselected.id if preselected is not None else None
        self._phase = "idle"          # idle | countdown | typing | cancelled
        self._overlay = None
        self._overlay_label = None
        self._worker_result = None
        self._sequence = DEFAULT_SEQUENCE
        self._char_delay_ms = DEFAULT_CHAR_DELAY_MS
        self._manual_context = t("autotype.manual_context")

        self.title(t("autotype.title"))
        self.geometry("660x540")
        # En segundo plano la ventana raíz está oculta (withdraw): un window
        # transient de una ventana oculta no se mapea en algunos WM (Cinnamon),
        # así que sólo marcamos transient si la raíz es visible.
        if root.winfo_viewable():
            self.transient(root)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda _e: self._cancel())

        self.context_var = tk.StringVar(value=self._manual_context)
        self.search_var = tk.StringVar()
        self.sequence_var = tk.StringVar(value=DEFAULT_SEQUENCE)
        self.delay_var = tk.IntVar(value=DEFAULT_CHAR_DELAY_MS)
        self.countdown_var = tk.IntVar(value=DEFAULT_COUNTDOWN_SECONDS)

        self._build_ui()
        self._load_contexts(app_title)
        self._refresh_list()

    # ------------------------------------------------------------------ #
    # Construcción de la interfaz
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(10, 8, 10, 0))
        top.pack(fill="x")

        ttk.Label(top, text=t("autotype.context_label")).grid(row=0, column=0, sticky="w")
        self.context_combo = ttk.Combobox(top, textvariable=self.context_var,
                                          state="readonly", width=48)
        self.context_combo.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        self.context_combo.bind("<<ComboboxSelected>>", lambda _e: self._refresh_list())

        ttk.Label(top, text=t("autotype.filter_label")).grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.search_entry = ttk.Entry(top, textvariable=self.search_var, width=32)
        self.search_entry.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(6, 0))
        self.search_entry.bind("<KeyRelease>", lambda _e: self._refresh_list())
        top.columnconfigure(1, weight=1)

        self.entry_tree = ttk.Treeview(self, columns=("titulo", "usuario", "url", "score"),
                                       show="headings", height=8)
        for col, text, width in (("titulo", t("common.title"), 180), ("usuario", t("common.user"), 150),
                                 ("url", t("common.url"), 210), ("score", t("autotype.score"), 70)):
            self.entry_tree.heading(col, text=text)
            self.entry_tree.column(col, width=width)
        self.entry_tree.pack(fill="both", expand=True, padx=10, pady=8)
        self.entry_tree.bind("<Double-1>", lambda _e: self._write())

        opts = ttk.Labelframe(self, text=t("autotype.options"), padding=(8, 4))
        opts.pack(fill="x", padx=10)
        ttk.Label(opts, text=t("autotype.sequence_label")).grid(row=0, column=0, sticky="w")
        self.sequence_entry = ttk.Entry(opts, textvariable=self.sequence_var, width=44)
        self.sequence_entry.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(opts, text=t("autotype.tokens"),
                  style="Muted.TLabel").grid(row=1, column=1, sticky="w")
        ttk.Label(opts, text=t("autotype.delay_label")).grid(row=2, column=0,
                                                                sticky="w", pady=(4, 0))
        ttk.Spinbox(opts, from_=10, to=500, increment=10,
                    textvariable=self.delay_var, width=6).grid(
            row=2, column=1, sticky="w", padx=(8, 0), pady=(4, 0))
        ttk.Label(opts, text=t("autotype.countdown_label")).grid(row=3, column=0, sticky="w")
        ttk.Spinbox(opts, from_=1, to=10, textvariable=self.countdown_var,
                    width=6).grid(row=3, column=1, sticky="w", padx=(8, 0))
        opts.columnconfigure(1, weight=1)

        bottom = ttk.Frame(self, padding=(10, 8))
        bottom.pack(fill="x", side="bottom")
        ttk.Label(bottom,
                  text=t("autotype.info"),
                  style="Muted.TLabel", wraplength=400,
                  justify="left").pack(side="left", fill="x", expand=True)
        ttk.Button(bottom, text=t("common.cancel"), style="Secondary.TButton",
                   command=self._cancel).pack(side="right", padx=(6, 0))
        ttk.Button(bottom, text=t("autotype.write"), command=self._write).pack(side="right")

    # ------------------------------------------------------------------ #
    # Contexto y lista de credenciales
    # ------------------------------------------------------------------ #

    def _load_contexts(self, app_title: str) -> None:
        """Rellena el combobox de contextos con las ventanas abiertas."""
        active = autotype.active_window_title()
        external = bool(active) and active.lower() != app_title.lower()
        contexts: list = []
        if external:
            contexts.append(active)
        for title in autotype.open_window_titles(exclude=(app_title,)):
            if title not in contexts:
                contexts.append(title)
        self.context_combo["values"] = [self._manual_context] + contexts
        if self._focus_target and external:
            # Hotkey global: la ventana enfocada antes de invocar es el destino.
            self.context_var.set(active)
        else:
            # Disparo desde dentro de la app: no hay destino fiable, modo manual.
            self.context_var.set(self._manual_context)

    def _refresh_list(self) -> None:
        context = self.context_var.get()
        context = "" if context == self._manual_context else context
        query = self.search_var.get().strip().lower()

        entries = autotype.match_entries(list(self.vault.entries.values()), context)
        if query:
            entries = [e for e in entries
                       if query in e.title.lower()
                       or query in e.username.lower()
                       or query in e.url.lower()]

        previous = self.entry_tree.selection()
        for iid in self.entry_tree.get_children():
            self.entry_tree.delete(iid)
        for entry in entries:
            self.entry_tree.insert("", "end", iid=entry.id, values=(
                entry.title, entry.username, entry.url,
                autotype.score_entry(entry, context)))

        if previous and previous[0] in self.entry_tree.get_children():
            self.entry_tree.selection_set(previous[0])
        elif self._preselect_id and self.entry_tree.exists(self._preselect_id):
            self.entry_tree.selection_set(self._preselect_id)

    # ------------------------------------------------------------------ #
    # Ejecución: cuenta atrás + hilo de escritura
    # ------------------------------------------------------------------ #

    def _write(self) -> None:
        selection = self.entry_tree.selection()
        if not selection:
            messagebox.showinfo(self.title(), t("autotype.err_no_selection"),
                                parent=self)
            return
        entry = self.vault.get_entry(selection[0])
        if entry is None:
            return
        sequence = self.sequence_var.get().strip() or DEFAULT_SEQUENCE
        try:
            autotype.parse_sequence(sequence, entry.username, entry.password)
        except autotype.AutoTypeError as exc:
            messagebox.showerror(self.title(), t("autotype.err_sequence", error=exc), parent=self)
            return
        if not entry.username and not entry.password:
            messagebox.showinfo(self.title(),
                                t("autotype.err_empty"), parent=self)
            return

        self.result_entry = entry
        self._sequence = sequence
        self._char_delay_ms = int(self.delay_var.get())
        self._phase = "countdown"
        self._worker_result = None
        self.withdraw()
        self._show_overlay()
        self._tick(int(self.countdown_var.get()))

    def _show_overlay(self) -> None:
        self._overlay = tk.Toplevel(self.master)
        apply_theme(self._overlay)
        self._overlay.title(t("autotype.overlay_title"))
        self._overlay.geometry("420x140+400+220")
        self._overlay.attributes("-topmost", True)
        self._overlay.protocol("WM_DELETE_WINDOW", self._abort)
        self._overlay.bind("<Escape>", lambda _e: self._abort())
        self._overlay_label = ttk.Label(self._overlay, text=t("autotype.overlay_prep"),
                                        anchor="center", justify="center", padding=12)
        self._overlay_label.pack(fill="both", expand=True)

    def _tick(self, remaining: int) -> None:
        if self._phase != "countdown":
            return
        if remaining <= 0:
            self._phase = "typing"
            self._overlay_label.config(text=t("autotype.overlay_title"))
            if self._focus_target and autotype.restore_focus(self._focus_target):
                # Dar tiempo al gestor de ventanas para activar el destino.
                time.sleep(0.25)
            threading.Thread(target=self._worker, daemon=True).start()
            self._poll_worker()
            return
        self._overlay_label.config(
            text=t("autotype.overlay_countdown", seconds=remaining))
        self.after(1000, self._tick, remaining - 1)

    def _worker(self) -> None:
        """Se ejecuta en un hilo aparte para no congelar la interfaz."""
        entry = self.result_entry
        try:
            summary = self._type_fn(self._sequence, entry.username, entry.password,
                                    char_delay_ms=self._char_delay_ms)
            self._worker_result = (True, "", summary)
        except Exception as exc:  # noqa: BLE001 - cualquier fallo se notifica
            self._worker_result = (False, str(exc), None)

    def _poll_worker(self) -> None:
        """Sondea el resultado del hilo desde el bucle principal de Tk."""
        if self._phase != "typing":
            return
        if self._worker_result is not None:
            ok, err, summary = self._worker_result
            self._finish(ok, err, summary)
            return
        self.after(100, self._poll_worker)

    def _finish(self, ok: bool, err: str, summary) -> None:
        entry = self.result_entry
        self._close_windows()
        if not ok:
            messagebox.showerror(t("autotype.title"),
                                 t("autotype.err_write", error=err), parent=self.master)
            self.on_status(t("autotype.status_failed"))
            return
        skipped = (summary or {}).get("skipped") or []
        msg = t("autotype.status_done", title=entry.title)
        if skipped:
            msg += t("autotype.status_skipped", chars="".join(skipped))
        self.on_status(msg)

    # ------------------------------------------------------------------ #
    # Cancelación y limpieza
    # ------------------------------------------------------------------ #

    def _abort(self) -> None:
        """Cierra el aviso; si la cuenta atrás sigue, cancela todo."""
        if self._phase == "countdown":
            self._phase = "cancelled"
            self._close_windows()
            self.on_status(t("autotype.status_cancelled"))
        else:
            self._close_overlay()  # la escritura ya está en curso

    def _cancel(self) -> None:
        self._phase = "cancelled"
        try:
            self.destroy()
        except tk.TclError:
            pass

    def _close_windows(self) -> None:
        self._close_overlay()
        try:
            self.destroy()
        except tk.TclError:
            pass

    def _close_overlay(self) -> None:
        if self._overlay is not None:
            try:
                self._overlay.destroy()
            except tk.TclError:
                pass
            self._overlay = None