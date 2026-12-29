"""
Pantalla de inicio de sesión / creación de base de datos.

Si el archivo `.ccdb` indicado existe, se pide la contraseña maestra para
desbloquearlo. Si no existe, se ofrece crear una base de datos nueva.

La ruta por defecto es la última base de datos usada (recordada en la
configuración de usuario) o `vault.ccdb` en el primer arranque.
"""

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core import config as app_config
from core.crypto import CryptoError, WrongPasswordError, VaultCorruptedError
from core.vault import Vault
from i18n import t

from .theme import apply_theme

APP_TITLE = "Crypton Creds"


class LoginWindow:
    """Ventana modal de desbloqueo/creación. Bloquea hasta obtener un vault."""

    def __init__(self, preset_path: "str | None" = None) -> None:
        self.preset_path = preset_path
        self.root = tk.Tk()
        apply_theme(self.root)
        self.root.title(t("login.window_title", app=APP_TITLE))
        self.root.geometry("440x320")
        self.root.resizable(False, False)
        self.vault: "Vault | None" = None
        self._build_ui()
        self.root.bind("<Return>", lambda _e: self._submit())

    def _build_ui(self) -> None:
        last_db = app_config.get_last_db()
        default_path = (
            self.preset_path
            or last_db
            or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "vault.ccdb")
        )
        self.db_path_var = tk.StringVar(value=os.path.normpath(default_path))
        self.password_var = tk.StringVar()
        self.confirm_var = tk.StringVar()

        frame = ttk.Frame(self.root, padding=24)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="🔐 " + APP_TITLE,
                  font=("TkDefaultFont", 18, "bold")).pack(pady=(0, 16))

        ttk.Label(frame, text=t("login.db_label"), anchor="w").pack(fill="x")
        path_row = ttk.Frame(frame)
        path_row.pack(fill="x", pady=(2, 12))
        self.db_entry = ttk.Entry(path_row, textvariable=self.db_path_var)
        self.db_entry.pack(side="left", fill="x", expand=True)
        # Actualiza el modo (crear/desbloquear) al teclear la ruta a mano.
        self.db_entry.bind("<KeyRelease>", lambda _e: self._update_mode())
        ttk.Button(path_row, text=t("login.browse"), width=10,
                   command=self._choose_path).pack(side="left", padx=(6, 0))

        self.password_label = ttk.Label(frame, text=t("login.master_password"))
        self.password_label.pack(anchor="w")
        self.password_entry = ttk.Entry(frame, textvariable=self.password_var,
                                        show="•")
        self.password_entry.pack(fill="x", pady=(2, 12))

        self.confirm_label = ttk.Label(frame, text=t("login.confirm_password"))
        self.confirm_entry = ttk.Entry(frame, textvariable=self.confirm_var, show="•")
        self.confirm_entry.pack(fill="x", pady=(2, 12))

        self.action_button = ttk.Button(frame, text=t("login.unlock"), command=self._submit)
        self.action_button.pack(fill="x", pady=16)

        ttk.Label(
            frame,
            text=t("login.crypto_note"),
            style="Muted.TLabel",
        ).pack(side="bottom")

        self._update_mode()
        self.root.after(100, self.password_entry.focus_set)

    def _choose_path(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title=t("login.choose_db"),
            defaultextension=".ccdb",
            filetypes=[("Crypton Creds", "*.ccdb"), (t("common.all_files"), "*.*")],
        )
        if path:
            self.db_path_var.set(path)
        self._update_mode()

    def _update_mode(self) -> None:
        """Muestra modo 'crear' si el archivo no existe, 'desbloquear' si no.

        Ajusta la geometría a cada modo para que el botón de acción sea
        siempre visible: el modo 'crear' añade el campo de confirmación
        y necesita ~65 px más que el modo 'desbloquear'.
        """
        exists = os.path.isfile(self.db_path_var.get())
        if exists:
            self.action_button.config(text=t("login.unlock"))
            self.password_label.config(text=t("login.master_password"))
            self.confirm_label.pack_forget()
            self.confirm_entry.pack_forget()
            self.root.geometry("440x330")
        else:
            self.action_button.config(text=t("login.create_db"))
            self.password_label.config(text=t("login.new_master_password"))
            self.confirm_label.pack(anchor="w", after=self.password_entry)
            self.confirm_entry.pack(fill="x", pady=(2, 12),
                                    after=self.confirm_label)
            self.root.geometry("440x395")

    def _submit(self) -> None:
        path = self.db_path_var.get().strip()
        password = self.password_var.get()
        if not path:
            messagebox.showwarning(APP_TITLE, t("login.err_no_path"))
            return
        if not password:
            messagebox.showwarning(APP_TITLE, t("login.err_no_password"))
            return
        exists = os.path.isfile(path)
        try:
            if exists:
                self.vault = Vault.unlock(path, password)
            else:
                confirm = self.confirm_var.get()
                if password != confirm:
                    messagebox.showerror(APP_TITLE, t("login.err_mismatch"))
                    return
                if len(password) < 8:
                    if not messagebox.askyesno(
                        APP_TITLE,
                        t("login.err_short_confirm"),
                    ):
                        return
                self.vault = Vault.create(path, password)
        except WrongPasswordError:
            messagebox.showerror(APP_TITLE, t("login.err_wrong_password"))
            self.password_var.set("")
            self.password_entry.focus_set()
        except VaultCorruptedError as exc:
            messagebox.showerror(APP_TITLE, t("login.err_invalid_db", error=exc))
        except CryptoError as exc:
            messagebox.showerror(APP_TITLE, t("login.err_crypto", error=exc))
        except OSError as exc:
            messagebox.showerror(APP_TITLE, t("login.err_file_access", error=exc))
        else:
            app_config.set_last_db(path)
            self.root.destroy()

    @classmethod
    def run(cls, preset_path: "str | None" = None) -> "Vault | None":
        """Ejecuta la ventana y devuelve el vault abierto (o None si falla).

        `preset_path` fuerza la ruta de la base de datos (p. ej. al bloquear
        la sesión o al cambiar de base de datos desde la ventana principal).
        """
        window = cls(preset_path=preset_path)
        window.root.mainloop()
        return window.vault