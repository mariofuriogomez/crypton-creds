"""
Ventana principal de Crypton Creds: árbol de grupos, lista de entradas y
panel de detalle, con búsqueda, generador, historial y bloqueo automático.
"""

import os
import queue
import socket
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Optional

from core import autotype
from core import config
from core.api import ApiServer
from core.globalhotkey import GlobalHotkey
from core.clipboard import copy_and_clear
from core.generator import GeneratorOptions, strength_label
from core.vault import Vault
from i18n import set_language, t

from .auto_type import AutoTypeWindow
from .dialogs import EntryDialog, GeneratorDialog, HistoryDialog
from .pairing_dialog import PairingDialog
from .settings_dialog import SettingsDialog
from .theme import apply_theme, style_menu, style_text

APP_TITLE = "Crypton Creds"
ALL_GROUPS = "__all__"


def _bg_socket_path() -> str:
    """Ruta del socket UNIX para hablar con la instancia en segundo plano."""
    return f"/tmp/crypton-creds-{os.getuid()}.sock"


def request_existing_background() -> bool:
    """Si hay Crypton Creds en segundo plano, le pide mostrar su ventana.

    Devuelve True si la orden se envió: el nuevo arranque debe terminar sin
    pedir sesión, porque la instancia existente ya tiene la base abierta.
    """
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(1.0)
        s.connect(_bg_socket_path())
        s.sendall(b"show\n")
        s.close()
        return True
    except OSError:
        return False


class AppWindow:
    """Ventana principal de la aplicación."""

    def __init__(self, vault: Vault, start_api: bool = False):
        self.vault = vault
        self.root = tk.Tk()
        apply_theme(self.root)
        self.root.title(APP_TITLE)
        self.root.geometry("1024x640")
        self.root.minsize(860, 500)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_background)
        self.selected_group_id = None
        self.current_entry = None
        self._mode = "exit"
        self.switch_path = None  # ruta elegida al cambiar de base de datos
        self._last_activity = time.time()
        self._in_background = False
        self._bg_sock = None
        self._bg_listener = None
        self._bg_stop = None
        self._bg_queue = None
        self._closing = False
        self._after_ids: list[str] = []
        self._api_server: "ApiServer | None" = None
        self._api_menu_var = tk.StringVar(value=t("menu.tools.api_enable"))
        self._api_menu = None        # menú "Herramientas" (se rellena al construirlo)
        self._api_menu_index = None  # índice del ítem de la API local
        self.show_password = tk.BooleanVar(value=False)
        # Preferencias persistentes (menú Herramientas → Preferencias…):
        # 0 en cualquiera de los timeouts significa "desactivado".
        self.lock_timeout_seconds = config.get_setting("lock_timeout_minutes") * 60
        self.clipboard_timeout_ms = config.get_setting("clipboard_clear_seconds") * 1000
        self._build_menu()
        self._build_toolbar()
        self._build_body()
        self._bind_events()
        self.refresh_groups()
        self.refresh_entries()
        self._schedule_idle_check()
        self._hotkey = None
        self._hotkey_started = False
        self._auto_window = None
        self._register_global_hotkey()
        self._api_pump()
        if start_api or config.get_setting("api_autostart"):
            self._toggle_api()

    # ------------------------------------------------------------------ #
    # Menú
    # ------------------------------------------------------------------ #

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label=t("menu.file.open_db"), command=self.open_database)
        file_menu.add_command(label=t("menu.file.new_db"), command=self.new_database)
        file_menu.add_separator()
        file_menu.add_command(label=t("menu.file.new_entry"), command=self.new_entry)
        file_menu.add_command(label=t("menu.file.import_csv"), command=self.import_csv)
        file_menu.add_command(label=t("menu.file.export_csv"), command=self.export_csv)
        file_menu.add_separator()
        file_menu.add_command(label=t("menu.file.save"), command=self.save)
        file_menu.add_command(label=t("menu.file.lock"), command=self.lock)
        file_menu.add_separator()
        file_menu.add_command(label=t("menu.file.quit"), command=self.exit_app)
        menubar.add_cascade(label=t("menu.file"), menu=file_menu)

        db_menu = tk.Menu(menubar, tearoff=0)
        db_menu.add_command(label=t("menu.db.new_group"), command=self.new_group)
        db_menu.add_command(label=t("menu.db.rename_group"), command=self.rename_group)
        db_menu.add_command(label=t("menu.db.delete_group"), command=self.delete_group)
        menubar.add_cascade(label=t("menu.db"), menu=db_menu)

        tools_menu = tk.Menu(menubar, tearoff=0)
        tools_menu.add_command(label=t("menu.tools.auto_type"),
                               command=self.auto_type)
        tools_menu.add_separator()
        tools_menu.add_command(label=t("menu.tools.generator"),
                               command=self.open_generator)
        tools_menu.add_separator()
        # add_command no admite `variable`; la etiqueta se sincroniza
        # con `_set_api_menu_label()` al activar/detener la API.
        tools_menu.add_command(label=self._api_menu_var.get(),
                               command=self._toggle_api)
        self._api_menu = tools_menu
        # Índice del ítem recién añadido: debe tomarse DESPUÉS del alta.
        self._api_menu_index = tools_menu.index("last")
        tools_menu.add_separator()
        tools_menu.add_command(label=t("menu.tools.settings"), command=self.open_settings)
        menubar.add_cascade(label=t("menu.tools"), menu=tools_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label=t("menu.help.about"), command=self._about)
        menubar.add_cascade(label=t("menu.help"), menu=help_menu)

        for menu in (menubar, file_menu, db_menu, tools_menu, help_menu):
            style_menu(menu)
        self.root.config(menu=menubar)

    # Barra de herramientas y búsqueda
    # ------------------------------------------------------------------ #

    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self.root, padding=(8, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text=t("toolbar.new_entry"), command=self.new_entry).pack(side="left", padx=2)
        ttk.Button(bar, text=t("toolbar.edit"), command=self.edit_entry).pack(side="left", padx=2)
        ttk.Button(bar, text=t("toolbar.delete"), style="Danger.TButton",
                   command=self.delete_entry).pack(side="left", padx=2)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(bar, text=t("toolbar.copy_user"), command=self.copy_username).pack(side="left", padx=2)
        ttk.Button(bar, text=t("toolbar.copy_pass"), command=self.copy_password).pack(side="left", padx=2)
        ttk.Button(bar, text=t("toolbar.generate"), command=self.open_generator).pack(side="left", padx=2)
        ttk.Button(bar, text=t("toolbar.autotype"), command=self.auto_type).pack(side="left", padx=2)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(bar, text=t("toolbar.import_csv"), command=self.import_csv).pack(side="left", padx=2)
        ttk.Button(bar, text=t("toolbar.export_csv"), command=self.export_csv).pack(side="left", padx=2)
        ttk.Button(bar, text=t("toolbar.lock"), command=self.lock).pack(side="right", padx=2)

        search_row = ttk.Frame(self.root, padding=(8, 0, 8, 6))
        search_row.pack(fill="x")
        ttk.Label(search_row, text=t("toolbar.search")).pack(side="left")
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_row, textvariable=self.search_var)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh_entries())
        ttk.Button(search_row, text=t("toolbar.clear"),
                   command=lambda: (self.search_var.set(""), self.refresh_entries())
                   ).pack(side="left")

    # ------------------------------------------------------------------ #
    # Cuerpo: grupos + entradas + detalle
    # ------------------------------------------------------------------ #

    def _build_body(self) -> None:
        paned = ttk.Panedwindow(self.root, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=8, pady=(0, 4))

        # --- Panel izquierdo: árbol de grupos ---
        left = ttk.Labelframe(paned, text=t("body.groups"), padding=4)
        self.group_tree = ttk.Treeview(left, selectmode="browse")
        self.group_tree.pack(fill="both", expand=True)
        self.group_tree.bind("<<TreeviewSelect>>", self._on_group_selected)
        self.group_menu = tk.Menu(self.root, tearoff=0)
        self.group_menu.add_command(label=t("body.group_new_sub"), command=self.new_group)
        self.group_menu.add_command(label=t("body.group_rename"), command=self.rename_group)
        self.group_menu.add_command(label=t("body.group_delete"), command=self.delete_group)
        style_menu(self.group_menu)
        self.group_tree.bind("<Button-3>", self._show_group_menu)
        paned.add(left, weight=1)

        # --- Panel derecho: lista de entradas + detalle ---
        right = ttk.Frame(paned)
        paned.add(right, weight=3)

        self.entry_tree = ttk.Treeview(right, columns=("titulo", "usuario", "url"), show="headings")
        self.entry_tree.heading("titulo", text=t("common.title"))
        self.entry_tree.heading("usuario", text=t("common.user"))
        self.entry_tree.heading("url", text=t("common.url"))
        self.entry_tree.column("titulo", width=200)
        self.entry_tree.column("usuario", width=160)
        self.entry_tree.column("url", width=220)
        self.entry_tree.pack(fill="both", expand=True)
        self.entry_tree.bind("<<TreeviewSelect>>", self._on_entry_selected)
        self.entry_menu = tk.Menu(self.root, tearoff=0)
        self.entry_menu.add_command(label=t("common.edit"), command=self.edit_entry)
        self.entry_menu.add_command(label=t("common.delete"), command=self.delete_entry)
        self.entry_menu.add_separator()
        self.entry_menu.add_command(label=t("common.copy_user"), command=self.copy_username)
        self.entry_menu.add_command(label=t("common.copy_pass"), command=self.copy_password)
        self.entry_menu.add_command(label=t("common.open_url"), command=self.open_url)
        self.entry_menu.add_command(label=t("common.history"), command=self.show_history)
        style_menu(self.entry_menu)
        self.entry_tree.bind("<Button-3>", self._show_entry_menu)
        self.entry_tree.bind("<Double-1>", lambda _e: self.edit_entry())

        detail = ttk.Labelframe(right, text=t("body.details"), padding=8)
        detail.pack(fill="x", pady=(6, 0))

        self.detail_title = ttk.Label(detail, font=("TkDefaultFont", 13, "bold"))
        self.detail_title.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))

        ttk.Label(detail, text=t("common.user_label")).grid(row=1, column=0, sticky="w")
        self.user_var = tk.StringVar()
        ttk.Entry(detail, textvariable=self.user_var, width=34).grid(row=1, column=1, sticky="ew")
        ttk.Button(detail, text="📋", width=3, command=self.copy_username).grid(row=1, column=2)

        ttk.Label(detail, text=t("common.password_label")).grid(row=2, column=0, sticky="w")
        self.pass_var = tk.StringVar()
        self.pass_entry = ttk.Entry(detail, textvariable=self.pass_var, show="•", width=34)
        self.pass_entry.grid(row=2, column=1, sticky="ew")
        pass_btns = ttk.Frame(detail)
        pass_btns.grid(row=2, column=2, sticky="e")
        ttk.Checkbutton(pass_btns, text="👁", variable=self.show_password,
                        command=self._apply_eye).pack(side="left")
        ttk.Button(pass_btns, text="🔑", width=3, command=self.copy_password).pack(side="left")

        ttk.Label(detail, text=t("common.url_label")).grid(row=3, column=0, sticky="w")
        self.url_var = tk.StringVar()
        ttk.Entry(detail, textvariable=self.url_var, width=34).grid(row=3, column=1, sticky="ew")
        ttk.Button(detail, text="🌐", width=3, command=self.open_url).grid(row=3, column=2)

        ttk.Label(detail, text=t("common.notes_label")).grid(row=4, column=0, sticky="nw")
        self.notes_text = tk.Text(detail, width=40, height=3)
        style_text(self.notes_text)
        self.notes_text.grid(row=4, column=1, columnspan=2, sticky="ew")

        self.strength_var = tk.StringVar()
        ttk.Label(detail, textvariable=self.strength_var,
                  style="Muted.TLabel"
                  ).grid(row=5, column=1, sticky="w", pady=(4, 0))
        ttk.Button(detail, text=t("common.save"),
                   command=self._save_detail).grid(
            row=5, column=3, sticky="e", pady=(4, 0), padx=(6, 0))
        ttk.Button(detail, text=t("body.history_btn"), command=self.show_history).grid(
            row=5, column=2, sticky="e", pady=(4, 0))
        detail.columnconfigure(1, weight=1)

        # --- Barra de estado ---
        self.status_var = tk.StringVar()
        ttk.Label(self.root, textvariable=self.status_var, style="Status.TLabel",
                  anchor="w").pack(fill="x", side="bottom")

    def _show_group_menu(self, event) -> None:
        self.group_tree.selection_set(self.group_tree.identify_row(event.y))
        self.group_menu.tk_popup(event.x_root, event.y_root)

    def _show_entry_menu(self, event) -> None:
        iid = self.entry_tree.identify_row(event.y)
        if iid:
            self.entry_tree.selection_set(iid)
            self.entry_menu.tk_popup(event.x_root, event.y_root)

    def _apply_eye(self) -> None:
        self.pass_entry.config(show="" if self.show_password.get() else "•")

    def _bind_events(self) -> None:
        self.root.bind("<Control-n>", lambda _e: self.new_entry())
        self.root.bind("<Control-Shift-E>", lambda _e: self.auto_type())
        self.root.bind("<Control-o>", lambda _e: self.open_database())
        self.root.bind("<Control-f>", lambda _e: self.search_entry.focus_set())
        self.root.bind("<Control-l>", lambda _e: self.lock())
        self.root.bind("<Control-comma>", lambda _e: self.open_settings())
        for seq in ("<Key>", "<Button-1>"):
            self.root.bind_all(seq, self._note_activity)

    def _note_activity(self, _event) -> None:
        self._last_activity = time.time()

    # ------------------------------------------------------------------ #
    # Refresco de listas
    # ------------------------------------------------------------------ #

    def refresh_groups(self) -> None:
        self.group_tree.delete(*self.group_tree.get_children())
        self.group_tree.insert("", "end", iid=ALL_GROUPS, text=t("body.all_entries"))
        roots = [g for g in self.vault.groups.values() if g.parent_id is None]
        for group in sorted(roots, key=lambda g: g.name.lower()):
            self._insert_group(group)
        selection = ALL_GROUPS
        if self.selected_group_id and self.group_tree.exists(self.selected_group_id):
            selection = self.selected_group_id
        self.group_tree.selection_set(selection)

    def _insert_group(self, group, parent_iid: str = "") -> None:
        iid = self.group_tree.insert(parent_iid, "end", iid=group.id,
                                     text="📁 " + group.name)
        children = [g for g in self.vault.groups.values() if g.parent_id == group.id]
        for child in sorted(children, key=lambda g: g.name.lower()):
            self._insert_group(child, iid)

    def refresh_entries(self) -> None:
        query = self.search_var.get().strip()
        if query:
            entries = self.vault.search(query)
            if self.selected_group_id is not None:
                in_group = set(map(id, self.vault.entries_in_group(self.selected_group_id)))
                entries = [e for e in entries if id(e) in in_group]
        else:
            entries = self.vault.entries_in_group(self.selected_group_id)

        for iid in self.entry_tree.get_children():
            self.entry_tree.delete(iid)
        for entry in entries:
            self.entry_tree.insert("", "end", iid=entry.id,
                                   values=(entry.title, entry.username, entry.url))

        lock_text = (t("status.lock_minutes", minutes=self.lock_timeout_seconds // 60)
                     if self.lock_timeout_seconds else t("status.disabled"))
        self.status_var.set(
            t("status.count", entries=len(entries),
              groups=len(self.vault.groups), lock=lock_text)
        )
        if entries:
            self.entry_tree.selection_set(entries[0].id)
            self.show_details(entries[0])
        else:
            self._clear_details()

    def _on_group_selected(self, _event) -> None:
        selection = self.group_tree.selection()
        self.selected_group_id = None if not selection or selection[0] == ALL_GROUPS else selection[0]
        self.refresh_entries()

    def _on_entry_selected(self, _event) -> None:
        selection = self.entry_tree.selection()
        if selection:
            entry = self.vault.get_entry(selection[0])
            if entry:
                self.show_details(entry)

    def show_details(self, entry) -> None:
        self.current_entry = entry
        self.detail_title.config(text=entry.title)
        self.user_var.set(entry.username)
        self.pass_var.set(entry.password)
        self.url_var.set(entry.url)
        self.notes_text.delete("1.0", "end")
        self.notes_text.insert("1.0", entry.notes)
        self.strength_var.set(
            t("common.strength", strength=t(strength_label(entry.password))) if entry.password else ""
        )
        self._apply_eye()

    def _save_detail(self) -> None:
        entry = self.current_entry
        if entry is None:
            messagebox.showinfo(APP_TITLE, t("errors.select_entry"))
            return
        self.vault.update_entry(
            entry.id,
            username=self.user_var.get(),
            password=self.pass_var.get(),
            url=self.url_var.get(),
            notes=self.notes_text.get("1.0", "end-1c"),
        )
        if not self.save():
            return
        refreshed = self.vault.get_entry(entry.id)
        if refreshed is not None:
            self.show_details(refreshed)
        self.refresh_entries()

    def _clear_details(self) -> None:
        self.current_entry = None
        self.detail_title.config(text="—")
        self.user_var.set("")
        self.pass_var.set("")
        self.url_var.set("")
        self.notes_text.delete("1.0", "end")
        self.strength_var.set("")

    def _schedule_after(self, delay_ms: int, callback) -> str:
        id_ = self.root.after(delay_ms, callback)
        self._after_ids.append(id_)
        return id_

    def _cancel_after(self, id_: Optional[str]) -> None:
        if id_ is None:
            return
        try:
            self.root.after_cancel(id_)
        except tk.TclError:
            pass
        try:
            self._after_ids.remove(id_)
        except ValueError:
            pass

    def _cancel_all_after(self) -> None:
        for id_ in list(self._after_ids):
            self._cancel_after(id_)

    def _schedule_idle_check(self) -> None:
        if self._closing or not self.root.winfo_exists():
            return
        if self._in_background:
            # En segundo plano no se bloquea por inactividad: la base debe
            # seguir desbloqueada para que el hotkey global pueda escribir.
            self._last_activity = time.time()
            self._schedule_after(10_000, self._schedule_idle_check)
            return
        idle = time.time() - self._last_activity
        if self.lock_timeout_seconds > 0 and idle > self.lock_timeout_seconds:
            messagebox.showinfo(APP_TITLE, t("status.auto_locked"))
            if self.lock():
                return
            self._schedule_after(10_000, self._schedule_idle_check)
            return
        else:
            self._schedule_after(10_000, self._schedule_idle_check)

    # ------------------------------------------------------------------ #
    # Acciones sobre entradas
    # ------------------------------------------------------------------ #

    def save(self) -> bool:
        try:
            self.vault.save()
            return True
        except Exception as exc:  # noqa: BLE001 - cualquier fallo debe avisarse al usuario
            messagebox.showerror(APP_TITLE, t("errors.save_failed", error=exc))
            return False

    def new_entry(self) -> None:
        dialog = EntryDialog(self.root, self.vault, group_id=self.selected_group_id)
        self.root.wait_window(dialog)  # esperar a que el usuario cierre el dialogo
        if not dialog.result:
            return
        entry = self.vault.add_entry(**dialog.result)
        self.save()
        # Garantizar visibilidad: sin filtro de búsqueda y en el grupo real de la entrada.
        self.search_var.set("")
        self.selected_group_id = entry.group_id
        self.group_tree.selection_set(entry.group_id or ALL_GROUPS)
        self.refresh_entries()
        if self.entry_tree.exists(entry.id):
            self.entry_tree.selection_set(entry.id)
            self.show_details(entry)

    def edit_entry(self) -> None:
        entry = self.current_entry
        if entry is None:
            messagebox.showinfo(APP_TITLE, t("errors.select_entry"))
            return
        dialog = EntryDialog(self.root, self.vault, entry=entry)
        self.root.wait_window(dialog)  # esperar a que el usuario cierre el dialogo
        if not dialog.result:
            return
        self.vault.update_entry(entry.id, **dialog.result)
        self.save()
        self.refresh_entries()
        if self.entry_tree.exists(entry.id):
            self.entry_tree.selection_set(entry.id)
            self.show_details(self.vault.get_entry(entry.id))

    def delete_entry(self) -> None:
        entry = self.current_entry
        if entry is None:
            messagebox.showinfo(APP_TITLE, t("errors.select_entry"))
            return
        if not messagebox.askyesno(APP_TITLE, t("confirm.delete_entry", title=entry.title),
                                   parent=self.root):
            return
        self.vault.delete_entry(entry.id)
        self.save()
        self.refresh_entries()

    def copy_username(self) -> None:
        if self.current_entry and self.current_entry.username:
            copy_and_clear(self.root, self.current_entry.username,
                           self.clipboard_timeout_ms)
            self.status_var.set(
                t("status.user_copied")
                + self._clipboard_note())

    def copy_password(self) -> None:
        if self.current_entry and self.current_entry.password:
            copy_and_clear(self.root, self.current_entry.password,
                           self.clipboard_timeout_ms)
            self.status_var.set(
                t("status.pass_copied")
                + self._clipboard_note())

    def _clipboard_note(self) -> str:
        """Nota de la barra de estado sobre la limpieza del portapapeles."""
        seconds = self.clipboard_timeout_ms // 1000
        return t("status.clipboard_note", seconds=seconds) if seconds else ""

    def open_url(self) -> None:
        if self.current_entry and self.current_entry.url:
            webbrowser.open(self.current_entry.url)

    def show_history(self) -> None:
        if self.current_entry is None:
            messagebox.showinfo(APP_TITLE, t("errors.select_entry"))
            return
        HistoryDialog(self.root, self.current_entry)

    # ------------------------------------------------------------------ #
    # Acciones sobre grupos
    # ------------------------------------------------------------------ #

    def _selected_group(self):
        if self.selected_group_id and self.selected_group_id in self.vault.groups:
            return self.vault.groups[self.selected_group_id]
        return None

    def new_group(self) -> None:
        parent = self._selected_group()
        where = (t("group.where_path", path=self.vault.group_path(parent.id))
                 if parent else t("group.where_root"))
        name = simpledialog.askstring(APP_TITLE, t("group.prompt_name", where=where),
                                      parent=self.root)
        if not name or not name.strip():
            return
        self.vault.add_group(name, parent_id=parent.id if parent else None)
        self.save()
        self.refresh_groups()

    def rename_group(self) -> None:
        group = self._selected_group()
        if group is None:
            messagebox.showinfo(APP_TITLE, t("errors.select_group"))
            return
        name = simpledialog.askstring(APP_TITLE, t("group.new_name"),
                                      initialvalue=group.name, parent=self.root)
        if not name or not name.strip():
            return
        self.vault.rename_group(group.id, name)
        self.save()
        self.refresh_groups()

    def delete_group(self) -> None:
        group = self._selected_group()
        if group is None:
            messagebox.showinfo(APP_TITLE, t("errors.select_group"))
            return
        if not messagebox.askyesno(
            APP_TITLE,
            t("confirm.delete_group", path=self.vault.group_path(group.id)),
            parent=self.root,
        ):
            return
        self.vault.delete_group(group.id)
        self.selected_group_id = None
        self.save()
        self.refresh_groups()
        self.refresh_entries()

    # ------------------------------------------------------------------ #
    # CSV, generador, bloqueo y cierre
    # ------------------------------------------------------------------ #

    def import_csv(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title=t("csv.import_title"),
            filetypes=[("CSV", "*.csv"), (t("common.all_files"), "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as fh:
                text = fh.read()
        except OSError as exc:
            messagebox.showerror(APP_TITLE, t("errors.read_file", error=exc))
            return
        try:
            count = self.vault.import_csv(text)
        except Exception as exc:  # CSV mal formado
            messagebox.showerror(APP_TITLE, t("errors.invalid_csv", error=exc))
            return
        if count == 0:
            messagebox.showinfo(APP_TITLE, t("csv.none_imported"))
            return
        self.save()
        self.refresh_groups()
        self.refresh_entries()
        messagebox.showinfo(APP_TITLE, t("csv.imported", count=count))

    def export_csv(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root, title=t("csv.export_title"),
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not path:
            return
        if not messagebox.askyesno(
            APP_TITLE,
            t("confirm.export_plain"),
            parent=self.root,
        ):
            return
        try:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(self.vault.export_csv())
        except OSError as exc:
            messagebox.showerror(APP_TITLE, t("errors.write_file", error=exc))
            return
        messagebox.showwarning(APP_TITLE, t("csv.exported_warning"))

    def open_generator(self) -> None:
        # Criterios por defecto desde las preferencias guardadas.
        options = GeneratorOptions(
            length=config.get_setting("gen_length"),
            uppercase=config.get_setting("gen_uppercase"),
            lowercase=config.get_setting("gen_lowercase"),
            digits=config.get_setting("gen_digits"),
            symbols=config.get_setting("gen_symbols"),
            avoid_ambiguous=config.get_setting("gen_avoid_ambiguous"),
            require_every_set=config.get_setting("gen_require_every_set"),
        )
        GeneratorDialog(self.root, options=options)

    def open_settings(self) -> None:
        """Abre el diálogo de preferencias y aplica los cambios guardados."""
        dialog = SettingsDialog(self.root)
        self.root.wait_window(dialog)  # esperar a que el usuario cierre el diálogo
        if not dialog.saved:
            return
        # Los timeouts se aplican en caliente; el arranque de la API, no.
        self.lock_timeout_seconds = config.get_setting("lock_timeout_minutes") * 60
        self.clipboard_timeout_ms = config.get_setting("clipboard_clear_seconds") * 1000
        self.refresh_entries()
        self.status_var.set(t("status.settings_saved"))
        if dialog.language_changed:
            # Se reconstruye la ventana completa en el nuevo idioma.
            set_language(config.get_setting("language"))
            self.save()
            self._stop_api()
            self._mode = "relaunch"
            self._closing = True
            self._cancel_all_after()
            self.root.destroy()

    def auto_type(self) -> None:
        """Escritura automática (Ctrl+Shift+E): escribir credenciales en la ventana destino."""
        if not autotype.backend_available():
            messagebox.showerror(
                APP_TITLE,
                t("autotype.no_backend"),
                parent=self.root,
            )
            return
        AutoTypeWindow(self.root, self.vault, app_title=APP_TITLE,
                       preselected=self.current_entry,
                       on_status=self.status_var.set)

    # ------------------------------------------------------------------ #
    # API local: servidor HTTP en 127.0.0.1 para otras apps
    # ------------------------------------------------------------------ #

    def _set_api_menu_label(self, text: str) -> None:
        """Cambia el texto del ítem de la API local en el menú Herramientas."""
        self._api_menu_var.set(text)
        if self._api_menu is not None and self._api_menu_index is not None:
            try:
                self._api_menu.entryconfig(self._api_menu_index, label=text)
            except tk.TclError:
                pass  # el menú ya se destruyó (cierre de la ventana)

    def _toggle_api(self) -> None:
        """Activa o desactiva el servidor de la API local (menú Herramientas)."""
        if self._api_server is not None:
            self._stop_api()
            self.status_var.set(t("status.api_disabled"))
            return
        server = ApiServer(self.vault, on_pair_request=self._ask_pairing)
        try:
            port = server.start()
        except OSError as exc:
            messagebox.showerror(APP_TITLE,
                                 t("api.start_failed", error=exc),
                                 parent=self.root)
            return
        self._api_server = server
        self._set_api_menu_label(t("menu.tools.api_stop"))
        self.status_var.set(
            t("status.api_active", port=port)
        )

    def _stop_api(self) -> None:
        """Detiene el servidor y olvida los tokens (se llama al bloquear/salir)."""
        if self._api_server is not None:
            self._api_server.stop()
            self._api_server = None
        self._set_api_menu_label(t("menu.tools.api_enable"))

    def _ask_pairing(self, client_name: str) -> bool:
        """Muestra el diálogo de aprobación; se ejecuta en el hilo de Tk."""
        dialog = PairingDialog(self.root, client_name)
        self.root.wait_window(dialog)
        return dialog.approved

    def _api_pump(self) -> None:
        """Procesa las peticiones de la API en el hilo de Tk (thread-safe)."""
        if self._closing or not self.root.winfo_exists():
            return
        if self._api_server is not None:
            self._api_server.pump_tasks()
        self._schedule_after(100, self._api_pump)

    # ------------------------------------------------------------------ #
    # Hotkey global Ctrl+Shift+E
    # ------------------------------------------------------------------ #

    def _register_global_hotkey(self) -> None:
        """Registra Ctrl+Shift+E en el servidor X (funciona sin foco en la app).

        Si la combinación está ocupada al iniciar (otra instancia arrancando a
        la vez, por ejemplo), se reintenta cada 3 s hasta conseguirla.
        """
        try:
            from Xlib import X
            modifiers = X.ControlMask | X.ShiftMask
        except Exception:  # noqa: BLE001 - sin Xlib no hay hotkey global
            return
        self._hotkey = GlobalHotkey("XK_e", modifiers, self._global_auto_type)
        self._try_grab_global_hotkey()

    def _try_grab_global_hotkey(self) -> None:
        """Intenta registrar el grab; si falla, programa un reintento."""
        if self._hotkey is None or self._hotkey_started:
            return
        try:
            grabbed = self._hotkey.start()
        except Exception:  # noqa: BLE001
            grabbed = False
        if grabbed:
            self._hotkey_started = True
            self._pump_hotkey()
            self.status_var.set(t("status.hotkey_active"))
            return
        self.status_var.set(t("status.hotkey_busy"))
        try:
            self._schedule_after(3000, self._retry_grab_global_hotkey)
        except tk.TclError:
            pass  # la ventana ya se cerró

    def _retry_grab_global_hotkey(self) -> None:
        if self._closing or not self.root.winfo_exists():
            return
        if self._hotkey is None or self._hotkey_started:
            return
        self._try_grab_global_hotkey()

    def _pump_hotkey(self) -> None:
        """Procesa los disparos del hotkey desde el bucle de Tk (thread-safe)."""
        if self._closing or not self.root.winfo_exists():
            return
        if self._hotkey is None:
            return
        self._hotkey.pump()
        self._schedule_after(100, self._pump_hotkey)

    def _global_auto_type(self) -> None:
        """Callback del hotkey global: abrir la ventana de escritura automática.

        Capture la ventana que tenía el foco ANTES de invocar la ventana de
        autoescritura; al pulsar 'Escribir' el foco se le devuelve al terminar
        la cuenta atrás (igual que KeePassXC).
        """
        if self._auto_window is not None:
            try:
                if self._auto_window.winfo_exists():
                    self._auto_window.lift()
                    self._auto_window.focus_force()
                    return
            except tk.TclError:
                self._auto_window = None
        target = autotype.active_window_id()
        if target == self.root.winfo_id():
            target = None  # el foco previo es la propia app: sin destino fiable
        try:
            win = AutoTypeWindow(self.root, self.vault, app_title=APP_TITLE,
                                 preselected=self.current_entry,
                                 on_status=self.status_var.set,
                                 focus_target=target)
        except Exception as exc:  # noqa: BLE001 - fallo visible en la terminal
            print("[crypton-creds]", t("console.auto_open_failed", error=exc),
                file=sys.stderr)
            return
        self._auto_window = win
        win.bind("<Destroy>", lambda e: self._on_auto_closed(e), add="+")
        self._force_auto_window_visible(win)

    def _force_auto_window_visible(self, win: AutoTypeWindow) -> None:
        """Garantiza que el diálogo se vea aunque la app esté oculta.

        Con la raíz withdraw (segundo plano) o iconificada (minimizada),
        Cinnamon no eleva el diálogo por sí solo: -topmost + lift +
        focus_force lo enfocan y muestran encima de todo. A los 600 ms se
        quita -topmost para que no tape a las demás ventanas después.
        """
        try:
            win.lift()
            win.attributes("-topmost", True)
            win.focus_force()
        except tk.TclError:
            return

        def _unset_topmost() -> None:
            try:
                if win.winfo_exists():
                    win.attributes("-topmost", False)
            except tk.TclError:
                pass

        try:
            win.after(600, _unset_topmost)
        except tk.TclError:
            pass

    def _on_auto_closed(self, event) -> None:
        if event.widget is self._auto_window:
            self._auto_window = None

    def open_database(self) -> None:
        """Abrir otra base de datos: cierra la actual y vuelve al login."""
        path = filedialog.askopenfilename(
            parent=self.root, title=t("db.open_title"),
            filetypes=[("Crypton Creds", "*.ccdb"), (t("common.all_files"), "*.*")],
        )
        if not path:
            return
        self._switch_database(path)

    def new_database(self) -> None:
        """Crear una base de datos nueva y cambiar a ella."""
        path = filedialog.asksaveasfilename(
            parent=self.root, title=t("db.new_title"),
            defaultextension=".ccdb",
            filetypes=[("Crypton Creds", "*.ccdb"), (t("common.all_files"), "*.*")],
        )
        if not path:
            return
        if os.path.isfile(path) and not messagebox.askyesno(
            APP_TITLE,
            t("confirm.db_exists", name=os.path.basename(path)),
            parent=self.root,
        ):
            return
        self._switch_database(path)

    def _switch_database(self, path: str) -> None:
        """Guarda y cierra la BD actual; el bucle principal abrirá la nueva.

        No hace falta preguntar por cambios sin guardar: cada operación ya
        autoguarda la base de datos (ver `save()` tras cada acción).
        """
        if not self.save():
            return
        self._stop_api()
        self.vault.lock()
        self.switch_path = path
        self._mode = "switch_db"
        self._closing = True
        self._cancel_all_after()
        self.root.destroy()

    def lock(self) -> bool:
        if not self.save():
            return False
        self._stop_api()
        self.vault.lock()
        self._mode = "lock"
        self._closing = True
        self._cancel_all_after()
        self.root.destroy()
        return True

    # ------------------------------------------------------------------ #
    # Segundo plano: la ventana se oculta pero el proceso y el hotkey siguen
    # ------------------------------------------------------------------ #

    def hide_to_background(self) -> None:
        """Oculta la ventana y mantiene el proceso vivo.

        El hotkey global (Ctrl+Shift+E) sigue activo aunque la ventana de la
        aplicación esté 'cerrada'. Un nuevo `python3 main.py` restaura la
        ventana; `pkill -f main.py` termina todo.
        """
        if self._in_background:
            return
        self._in_background = True
        self._last_activity = time.time()
        self.root.withdraw()
        self._start_bg_listener()
        self._drain_bg_queue()
        print("[crypton-creds]", t("console.bg_message"), file=sys.stderr)

    def _start_bg_listener(self) -> None:
        """Abre el socket UNIX que recibe las órdenes 'show'/'quit'."""
        path = _bg_socket_path()
        try:
            if os.path.exists(path):
                os.unlink(path)
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.bind(path)
            s.listen(1)
            self._bg_sock = s
            self._bg_stop = threading.Event()
            self._bg_queue = queue.Queue()
            self._bg_listener = threading.Thread(target=self._bg_listen_loop,
                                                 daemon=True)
            self._bg_listener.start()
        except OSError as exc:  # noqa: BLE001 - sin socket, el hotkey sigue
            print("[crypton-creds]", t("console.no_socket", error=exc), file=sys.stderr)

    def _bg_listen_loop(self) -> None:
        s = self._bg_sock
        if s is None:
            return
        while self._bg_stop is not None and not self._bg_stop.is_set():
            try:
                conn, _addr = s.accept()
            except OSError:
                break  # socket cerrado al parar
            try:
                cmd = conn.recv(64).decode("utf-8", "replace").strip()
                if cmd in ("show", "quit"):
                    self._bg_queue.put(cmd)
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def _drain_bg_queue(self) -> None:
        """Procesa las órdenes del socket en el hilo de Tk (thread-safe)."""
        if self._closing or not self.root.winfo_exists():
            return
        try:
            while True:
                cmd = self._bg_queue.get_nowait()
                if cmd == "show":
                    self._restore_from_background()
                elif cmd == "quit":
                    self.exit_app()
        except queue.Empty:
            pass
        if self._in_background:
            self._schedule_after(100, self._drain_bg_queue)

    def _restore_from_background(self) -> None:
        self._in_background = False
        self._last_activity = time.time()
        # Restaura la UI primero (respuesta inmediata); el listener se para después.
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self._stop_bg_listener()

    def _stop_bg_listener(self) -> None:
        if self._bg_stop is not None:
            self._bg_stop.set()
        if self._bg_sock is not None:
            path = _bg_socket_path()
            # Auto-conexión para despertar el accept() bloqueado del hilo:
            # cerrar el socket no interrumpe de forma fiable un accept() bloqueado.
            try:
                w = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                w.settimeout(0.5)
                w.connect(path)
                w.close()
            except OSError:
                pass
            try:
                if os.path.exists(path):
                    os.unlink(path)
            except OSError:
                pass
            try:
                self._bg_sock.close()
            except OSError:
                pass
            self._bg_sock = None
        if self._bg_listener is not None:
            self._bg_listener.join(timeout=0.5)
            self._bg_listener = None

    def exit_app(self) -> None:
        if not self.save():
            return
        self._stop_bg_listener()
        self._stop_api()
        self.vault.lock()
        self._mode = "exit"
        self._closing = True
        self._cancel_all_after()
        self.root.destroy()

    def _about(self) -> None:
        messagebox.showinfo(
            APP_TITLE,
            t("about.text", app=APP_TITLE),
        )

    def run(self) -> str:
        """Ejecuta el bucle principal y devuelve el modo de salida.

        Modos: 'exit', 'lock', 'relaunch' o 'switch_db'. Al terminar
        libera el hotkey para que no quede ocupado por esta instancia.
        global para que no quede ocupado por esta instancia.
        """
        try:
            self.root.mainloop()
        finally:
            if self._hotkey is not None:
                self._hotkey.stop()
        return self._mode