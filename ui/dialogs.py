"""
Diálogos modales: entrada de credencial, generador de contraseñas e historial.
"""

import time
import tkinter as tk
from tkinter import messagebox, ttk

from core import config
from core.generator import GeneratorOptions, generate, strength_label
from core.vault import Vault
from i18n import t

from .theme import apply_theme, style_text


class EntryDialog(tk.Toplevel):
    """Crear o editar una entrada. Resultado en `self.result` (dict o None)."""

    def __init__(self, parent, vault: Vault, entry=None, group_id=None):
        super().__init__(parent)
        apply_theme(self)
        self.title(t("dialog.entry.edit_title") if entry else t("dialog.entry.new_title"))
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        self.vault = vault
        self._no_group = t("dialog.entry.no_group")

        self.title_var = tk.StringVar(value=entry.title if entry else "")
        self.user_var = tk.StringVar(value=entry.username if entry else "")
        self.pass_var = tk.StringVar(value=entry.password if entry else "")
        self.url_var = tk.StringVar(value=entry.url if entry else "")
        self.show_pass = tk.BooleanVar(value=False)
        self.totp_var = tk.StringVar(value=entry.totp_secret if entry else "")
        self.expiry_var = tk.StringVar(
            value=time.strftime("%Y-%m-%d", time.localtime(entry.expiry_date))
            if entry and entry.expiry_date else ""
        )
        self.tags_var = tk.StringVar(value=", ".join(entry.tags) if entry else "")
        self.custom_fields = dict(entry.custom_fields) if entry else {}
        self._custom_field_rows = []

        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)

        names = [self._no_group] + [vault.group_path(g.id) for g in vault.groups.values()]
        self.group_var = tk.StringVar()

        grid_row = 0
        for label, var in [(t("dialog.entry.title_label"), self.title_var),
                           (t("common.user_label"), self.user_var),
                           (t("common.url_label"), self.url_var)]:
            ttk.Label(body, text=label).grid(row=grid_row, column=0, sticky="w", pady=3)
            ttk.Entry(body, textvariable=var, width=40).grid(
                row=grid_row, column=1, columnspan=2, sticky="ew", pady=3
            )
            grid_row += 1

        ttk.Label(body, text=t("dialog.entry.group_label")).grid(row=grid_row, column=0, sticky="w", pady=3)
        ttk.Combobox(body, textvariable=self.group_var, values=names, width=38
                     ).grid(row=grid_row, column=1, columnspan=2, sticky="ew", pady=3)
        grid_row += 1

        ttk.Label(body, text=t("common.password_label")).grid(row=grid_row, column=0, sticky="w", pady=3)
        pass_row = ttk.Frame(body)
        pass_row.grid(row=grid_row, column=1, columnspan=2, sticky="ew", pady=3)
        self.pass_entry = ttk.Entry(pass_row, textvariable=self.pass_var, show="•", width=30)
        self.pass_entry.pack(side="left", fill="x", expand=True)
        ttk.Checkbutton(pass_row, text="👁", variable=self.show_pass,
                        command=self._toggle_pass).pack(side="left", padx=(4, 0))
        ttk.Button(pass_row, text=t("common.generate"), width=8,
                   command=self._open_generator).pack(side="left", padx=(4, 0))
        grid_row += 1

        # --- TOTP ---
        ttk.Label(body, text=t("dialog.entry.totp_label")).grid(row=grid_row, column=0, sticky="w", pady=3)
        totp_row = ttk.Frame(body)
        totp_row.grid(row=grid_row, column=1, columnspan=2, sticky="ew", pady=3)
        ttk.Entry(totp_row, textvariable=self.totp_var, width=30).pack(side="left", fill="x", expand=True)
        ttk.Button(totp_row, text=t("dialog.entry.gen_totp"), width=10,
                   command=self._gen_totp).pack(side="left", padx=(4, 0))
        ttk.Label(totp_row, text=t("dialog.entry.totp_hint"),
                  style="Muted.TLabel").pack(side="left", padx=(8, 0))
        grid_row += 1

        # --- Expiración ---
        ttk.Label(body, text=t("dialog.entry.expiry_label")).grid(row=grid_row, column=0, sticky="w", pady=3)
        expiry_row = ttk.Frame(body)
        expiry_row.grid(row=grid_row, column=1, columnspan=2, sticky="ew", pady=3)
        ttk.Entry(expiry_row, textvariable=self.expiry_var, width=30).pack(side="left", fill="x", expand=True)
        ttk.Label(expiry_row, text=t("dialog.entry.expiry_hint"),
                  style="Muted.TLabel").pack(side="left", padx=(8, 0))
        grid_row += 1

        # --- Etiquetas ---
        ttk.Label(body, text=t("dialog.entry.tags_label")).grid(row=grid_row, column=0, sticky="w", pady=3)
        ttk.Entry(body, textvariable=self.tags_var, width=40).grid(
            row=grid_row, column=1, columnspan=2, sticky="ew", pady=3
        )
        ttk.Label(body, text=t("dialog.entry.tags_hint"),
                  style="Muted.TLabel").grid(row=grid_row + 1, column=1, columnspan=2, sticky="w", pady=(0, 4))
        grid_row += 2

        # --- Notas ---
        ttk.Label(body, text=t("common.notes_label")).grid(row=grid_row, column=0, sticky="nw", pady=3)
        self.notes_widget = tk.Text(body, width=40, height=4)
        style_text(self.notes_widget)
        self.notes_widget.insert("1.0", entry.notes if entry else "")
        self.notes_widget.grid(row=grid_row, column=1, columnspan=2, sticky="ew", pady=3)
        grid_row += 1

        # --- Campos personalizados ---
        cf_frame = ttk.Labelframe(body, text=t("dialog.entry.custom_fields"), padding=6)
        cf_frame.grid(row=grid_row, column=0, columnspan=3, sticky="ew", pady=(8, 4))
        grid_row += 1
        self.cf_list_frame = ttk.Frame(cf_frame)
        self.cf_list_frame.pack(fill="x", expand=True)
        cf_header = ttk.Frame(cf_frame)
        cf_header.pack(fill="x", pady=(0, 2))
        cf_header.columnconfigure(1, weight=1)
        ttk.Label(cf_header, text=t("dialog.entry.custom_field_key")).grid(
            row=0, column=0, sticky="w")
        ttk.Label(cf_header, text=t("dialog.entry.custom_field_value")).grid(
            row=0, column=1, sticky="w", padx=(4, 0))
        ttk.Button(cf_frame, text=t("dialog.entry.add_custom_field"),
                   command=self._add_custom_field_row).pack(anchor="w", pady=(4, 0))
        self._refresh_custom_field_rows()

        buttons = ttk.Frame(body)
        buttons.grid(row=grid_row, column=0, columnspan=3, pady=(12, 0), sticky="e")
        ttk.Button(buttons, text=t("common.cancel"), style="Secondary.TButton",
                   command=self.destroy).pack(side="left", padx=4)
        ttk.Button(buttons, text=t("common.save"), command=self._save).pack(side="left", padx=4)

        if entry is not None:
            self.group_var.set(vault.group_path(entry.group_id) if entry.group_id else self._no_group)
        elif group_id:
            self.group_var.set(vault.group_path(group_id) if group_id else self._no_group)
        else:
            self.group_var.set(self._no_group)

        self.grab_set()
        self.bind("<Return>", lambda _e: self._save())

    def _toggle_pass(self) -> None:
        self.pass_entry.config(show="" if self.show_pass.get() else "•")

    def _open_generator(self) -> None:
        GeneratorDialog(
            self,
            on_use=self._set_generated,
            require_every_set=config.get_setting("gen_require_every_set"),
        )

    def _set_generated(self, password: str) -> None:
        self.pass_var.set(password)
        self.show_pass.set(True)
        self._toggle_pass()

    def _gen_totp(self) -> None:
        """Genera un nuevo secreto TOTP base32."""
        secret = self.vault.generate_totp_secret()
        if secret:
            self.totp_var.set(secret)

    def _add_custom_field_row(self) -> None:
        """Añade una fila para un campo personalizado clave-valor."""
        row = ttk.Frame(self.cf_list_frame)
        row.pack(fill="x", pady=1)
        key_var = tk.StringVar()
        val_var = tk.StringVar()
        row.columnconfigure(1, weight=1)
        ttk.Entry(row, textvariable=key_var, width=20).grid(
            row=0, column=0, sticky="w", padx=(0, 4))
        ttk.Entry(row, textvariable=val_var).grid(
            row=0, column=1, sticky="ew", padx=(0, 4))
        ttk.Button(row, text="✕", width=3,
                   command=lambda: self._remove_custom_field_row(row)).grid(
            row=0, column=2, sticky="e")
        self._custom_field_rows.append((row, key_var, val_var))

    def _remove_custom_field_row(self, row: ttk.Frame) -> None:
        self._custom_field_rows = [
            (r, k, v) for (r, k, v) in self._custom_field_rows if r is not row
        ]
        row.destroy()

    def _refresh_custom_field_rows(self) -> None:
        for row in self.cf_list_frame.winfo_children():
            row.destroy()
        self._custom_field_rows = []
        for key, val in self.custom_fields.items():
            row = ttk.Frame(self.cf_list_frame)
            row.pack(fill="x", pady=1)
            key_var = tk.StringVar(value=key)
            val_var = tk.StringVar(value=val)
            ttk.Entry(row, textvariable=key_var, width=20).pack(side="left", padx=(0, 4))
            ttk.Entry(row, textvariable=val_var, width=30).pack(side="left", fill="x", expand=True)
            ttk.Button(row, text="✕", width=3,
                       command=lambda: self._remove_custom_field_row(row)).pack(side="left", padx=(4, 0))
            self._custom_field_rows.append((row, key_var, val_var))

    def _save(self) -> None:
        title = self.title_var.get().strip()
        if not title:
            messagebox.showwarning(self.title(), t("dialog.entry.err_title_required"), parent=self)
            return

        # Validar fecha de expiración si se proporciona.
        expiry_date = None
        expiry_text = self.expiry_var.get().strip()
        if expiry_text:
            try:
                expiry_date = time.mktime(time.strptime(expiry_text, "%Y-%m-%d"))
            except ValueError:
                messagebox.showerror(
                    self.title(),
                    t("dialog.entry.err_expiry_format"),
                    parent=self,
                )
                return

        group_name = self.group_var.get()
        group = None
        if group_name and group_name != self._no_group:
            group = self.vault.find_group_by_path(group_name)

        # Recopilar campos personalizados.
        custom_fields = {}
        for _row, key_var, val_var in self._custom_field_rows:
            k = key_var.get().strip()
            v = val_var.get()
            if k:
                custom_fields[k] = v

        self.result = {
            "title": title,
            "username": self.user_var.get(),
            "password": self.pass_var.get(),
            "url": self.url_var.get(),
            "notes": self.notes_widget.get("1.0", "end-1c"),
            "group_id": group.id if group else None,
            "totp_secret": self.totp_var.get().strip(),
            "expiry_date": expiry_date,
            "custom_fields": custom_fields,
            "tags": [t_.strip() for t_ in self.tags_var.get().split(",") if t_.strip()],
        }
        self.destroy()


class GeneratorDialog(tk.Toplevel):
    """Generador de contraseñas con criterios configurables."""

    def __init__(self, parent, on_use=None, options: GeneratorOptions = None,
                 require_every_set: bool = True):
        super().__init__(parent)
        apply_theme(self)
        self.title(t("dialog.generator.title"))
        self.resizable(False, False)
        self.transient(parent)
        self.on_use = on_use

        self.result_var = tk.StringVar()
        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)

        ttk.Label(body, textvariable=self.result_var, style="Result.TLabel",
                  anchor="center", width=34
                  ).grid(row=0, column=0, columnspan=2, ipady=6, pady=(0, 8))

        # Criterios iniciales: los que llegan del diálogo de preferencias,
        # o los defectos del generador si no se pasan.
        if options is not None:
            self._defaults = options
        else:
            self._defaults = GeneratorOptions(require_every_set=require_every_set)
        self.length_var = tk.IntVar(value=self._defaults.length)
        ttk.Label(body, text=t("dialog.generator.length")).grid(row=1, column=0, sticky="w")
        ttk.Spinbox(body, from_=6, to=64, textvariable=self.length_var, width=6,
                    command=self._regenerate).grid(row=1, column=1, sticky="w")
        ttk.Scale(body, from_=6, to=64, orient="horizontal",
                  command=lambda v: self._set_length(int(float(v)))
                  ).grid(row=2, column=0, columnspan=2, sticky="ew")

        self.checks = {}
        labels = [
            ("uppercase", t("dialog.generator.opt_upper")),
            ("lowercase", t("dialog.generator.opt_lower")),
            ("digits", t("dialog.generator.opt_digits")),
            ("symbols", t("dialog.generator.opt_symbols")),
            ("avoid_ambiguous", t("dialog.generator.opt_avoid")),
            ("require_every_set", t("dialog.generator.opt_require")),
        ]
        for i, (attr, label) in enumerate(labels, start=3):
            var = tk.BooleanVar(value=getattr(self._defaults, attr))
            self.checks[attr] = var
            ttk.Checkbutton(body, text=label, variable=var,
                            command=self._regenerate).grid(row=i, column=0,
                                                           columnspan=2, sticky="w")

        row = 3 + len(labels)
        self.strength_var = tk.StringVar()
        ttk.Label(body, textvariable=self.strength_var,
                  style="Muted.TLabel").grid(row=row, column=0, columnspan=2, sticky="w")

        buttons = ttk.Frame(body)
        buttons.grid(row=row + 1, column=0, columnspan=2, pady=(10, 0), sticky="e")
        ttk.Button(buttons, text=t("dialog.generator.regenerate"), command=self._regenerate).pack(side="left", padx=3)
        ttk.Button(buttons, text=t("common.copy"), command=self._copy).pack(side="left", padx=3)
        if self.on_use:
            ttk.Button(buttons, text=t("dialog.generator.use"), command=self._use).pack(side="left", padx=3)
        ttk.Button(buttons, text=t("common.close"), style="Secondary.TButton",
                   command=self.destroy).pack(side="left", padx=3)

        self._regenerate()

    def _set_length(self, value: int) -> None:
        self.length_var.set(value)
        self._regenerate()

    def _regenerate(self) -> None:
        opts = GeneratorOptions(
            length=max(6, min(64, self.length_var.get())),
            uppercase=self.checks["uppercase"].get(),
            lowercase=self.checks["lowercase"].get(),
            digits=self.checks["digits"].get(),
            symbols=self.checks["symbols"].get(),
            avoid_ambiguous=self.checks["avoid_ambiguous"].get(),
            require_every_set=self.checks["require_every_set"].get(),
        )
        try:
            password = generate(opts)
        except ValueError as exc:
            key = getattr(exc, "message_key", None)
            if key:
                self.result_var.set("⚠ " + t(key, **getattr(exc, "params", {})))
            else:
                self.result_var.set("⚠ " + str(exc))
            self.strength_var.set("")
            return
        self.result_var.set(password)
        self.strength_var.set(
            t("common.strength", strength=t(strength_label(password)))
        )

    def _copy(self) -> None:
        if self.result_var.get() and not self.result_var.get().startswith("⚠"):
            self.clipboard_clear()
            self.clipboard_append(self.result_var.get())
            self.update()

    def _use(self) -> None:
        if self.on_use and self.result_var.get() and not self.result_var.get().startswith("⚠"):
            self.on_use(self.result_var.get())
            self.destroy()


class HistoryDialog(tk.Toplevel):
    """Muestra el historial de contraseñas de una entrada."""

    def __init__(self, parent, entry):
        super().__init__(parent)
        apply_theme(self)
        self.title(t("dialog.history.title", title=entry.title))
        self.geometry("480x260")
        self.transient(parent)
        self.reveal = tk.BooleanVar(value=False)

        toolbar = ttk.Frame(self, padding=(8, 6))
        toolbar.pack(fill="x")
        ttk.Checkbutton(toolbar, text=t("dialog.history.reveal"), variable=self.reveal,
                        command=self._refresh).pack(side="left")

        self.tree = ttk.Treeview(self, columns=("fecha", "password"), show="headings")
        self.tree.heading("fecha", text=t("dialog.history.date"))
        self.tree.heading("password", text=t("common.password"))
        self.tree.column("fecha", width=150)
        self.tree.column("password", width=300)
        self.tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        rows = [(t("dialog.history.current"), entry.password or t("dialog.history.empty"))] + [
            (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item["timestamp"])),
             item["password"])
            for item in sorted(entry.history, key=lambda i: i["timestamp"], reverse=True)
        ]
        self._rows = rows
        self._refresh()

    def _refresh(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        for date, password in self._rows:
            display = password if self.reveal.get() else ("•" * min(len(password), 16))
            self.tree.insert("", "end", values=(date, display))