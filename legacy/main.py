import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, scrolledtext, filedialog
from cryptography.fernet import Fernet
import sqlite3
import os
import hashlib
import random
import string
from datetime import datetime
from pathlib import Path

# --- Configuración Global ---
class PasswordManager:
    def __init__(self):
        self.app = tk.Tk()
        self.app.title("🔐 KeePassXC Clone - Gestor de Contraseñas")
        self.app.geometry("900x700")
        self.app.minsize(800, 600)
        
        # Cargar o generar clave
        self.key = self._load_key()
        
        # Inicializar base de datos
        self.db_path = "passwords.db"
        self._init_database()
        
        # Cifrado
        self.fernet = Fernet(self.key)
        
        # Configurar estilos
        self._setup_styles()
        
        # Crear interfaz
        self._create_ui()
        
        # Variables
        self.selected_id = None
        self.passwords = []
        
        # --- Criterios de complejidad para el generador ---
        self.complexity_criteria = {
            'uppercase': False,
            'lowercase': False,
            'numbers': False,
            'symbols': False
        }
        
    def _load_key(self):
        key_path = "encryption.key"
        if os.path.exists(key_path):
            with open(key_path, "rb") as f:
                return f.read()
        else:
            key = Fernet.generate_key()
            with open(key_path, "wb") as f:
                f.write(key)
            return key
    
    def _init_database(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Tabla principal de credenciales
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS credentials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                username TEXT,
                password BLOB,
                url TEXT,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # TABLA DE HISTORIAL
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                credential_id INTEGER,
                old_password TEXT,
                new_password TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Índice para búsqueda rápida en historial
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_history_cred_id ON history(credential_id)
        """)
        
        conn.commit()
        conn.close()
    
    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use('clam')
        
        # Estilo para la lista
        self.tree_style = ttk.Style()
        self.tree_style.configure('Treeview', 
            font=('Segoe UI', 10),
            rowheight=25,
            background='#f5f5f5',
            fieldbackground='#f5f5f5')
        
        # Estilo para botones
        self.button_style = ttk.Style()
        self.button_style.configure('Primary.TButton',
            font=('Segoe UI', 10),
            padding=10)
    
    def _create_ui(self):
        # Frame principal
        main_frame = ttk.Frame(self.app)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Frame superior (menú y búsqueda)
        top_frame = ttk.Frame(main_frame)
        top_frame.pack(fill=tk.X, pady=(0, 10))
        
        # Título
        title_label = ttk.Label(top_frame, text="🔐 KeePassXC Clone", 
            font=('Segoe UI', 16, 'bold'))
        title_label.pack(side=tk.LEFT, padx=5)
        
        # Barra de búsqueda
        search_frame = ttk.Frame(top_frame)
        search_frame.pack(side=tk.RIGHT, padx=10)
        
        self.search_var = tk.StringVar()
        search_entry = ttk.Entry(search_frame, textvariable=self.search_var, 
            width=30)
        search_entry.pack(side=tk.LEFT, padx=5)
        search_entry.bind('<KeyRelease>', self._on_search)
        
        ttk.Button(search_frame, text="🔍", command=self._on_search).pack(side=tk.LEFT, padx=5)
        
        # Botones de acción
        action_frame = ttk.Frame(top_frame)
        action_frame.pack(side=tk.RIGHT, padx=5)
        
        ttk.Button(action_frame, text="➕", command=self._add_entry).pack(side=tk.LEFT, padx=2)
        ttk.Button(action_frame, text="✏️", command=self._edit_entry).pack(side=tk.LEFT, padx=2)
        ttk.Button(action_frame, text="🗑️", command=self._delete_entry).pack(side=tk.LEFT, padx=2)
        ttk.Button(action_frame, text="📋 Historial", command=self._show_history).pack(side=tk.LEFT, padx=2)
        
        # --- BOTÓN SALIR ---
        ttk.Button(action_frame, text="❌ Salir", command=self._exit_app).pack(side=tk.LEFT, padx=2)
        
        # --- BOTÓN DE PREVISUALIZACIÓN OCULTA ---
        self.preview_label = ttk.Label(main_frame, text="••••••••", foreground='gray')
        self.preview_label.pack(side=tk.LEFT, padx=5)
        
        # Frame de la lista
        list_frame = ttk.Frame(main_frame)
        list_frame.pack(fill=tk.BOTH, expand=True)
        
        # Scrollbar
        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Treeview
        columns = ('id', 'title', 'username', 'password', 'url', 'notes', 'created_at')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings',
            yscrollcommand=scrollbar.set)
        
        # Configurar columnas
        self.tree.heading('id', text='ID')
        self.tree.heading('title', text='Título')
        self.tree.heading('username', text='Usuario')
        self.tree.heading('password', text='Contraseña')
        self.tree.heading('url', text='URL')
        self.tree.heading('notes', text='Notas')
        self.tree.heading('created_at', text='Fecha')
        
        self.tree.column('id', width=50, anchor=tk.CENTER)
        self.tree.column('title', width=200, anchor=tk.W)
        self.tree.column('username', width=150, anchor=tk.CENTER)
        self.tree.column('password', width=150, anchor=tk.CENTER)
        self.tree.column('url', width=150, anchor=tk.CENTER)
        self.tree.column('notes', width=150, anchor=tk.W)
        self.tree.column('created_at', width=100, anchor=tk.CENTER)
        
        self.tree.pack(fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.tree.yview)
        
        # Bindings
        self.tree.bind('<<TreeviewSelect>>', self._on_select)
        
        # Frame inferior (detalles)
        detail_frame = ttk.LabelFrame(main_frame, text="Detalles de la Entrada", padding=10)
        detail_frame.pack(fill=tk.X, padx=10, pady=10)
        
        # Campos de detalles
        self._create_detail_fields(detail_frame)
        
        # Frame inferior (estadísticas)
        stats_frame = ttk.Frame(main_frame)
        stats_frame.pack(fill=tk.X, padx=10, pady=10)
        
        self._create_stats_frame(stats_frame)
        
        # Bindings de teclado
        self.app.bind('<Control-e>', self._on_keyboard_shortcut)
    
    def _create_detail_fields(self, parent):
        # Título
        ttk.Label(parent, text="Título:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=5)
        self.title_var = tk.StringVar()
        ttk.Entry(parent, textvariable=self.title_var, width=40).grid(row=0, column=1, sticky=tk.W, padx=5, pady=5)
        
        # Usuario
        ttk.Label(parent, text="Usuario:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=5)
        self.username_var = tk.StringVar()
        ttk.Entry(parent, textvariable=self.username_var, width=40).grid(row=1, column=1, sticky=tk.W, padx=5, pady=5)
        
        # --- CONTRASEÑA CON OCULTAR/MOSTRAR ---
        ttk.Label(parent, text="Contraseña:").grid(row=2, column=0, sticky=tk.W, padx=5, pady=5)
        self.password_var = tk.StringVar()
        self.password_var.set("")
        
        # Crear entry con show='*' para ocultar
        self.password_entry = ttk.Entry(parent, textvariable=self.password_var, width=40, show='*')
        self.password_entry.grid(row=2, column=1, sticky=tk.W, padx=5, pady=5)
        
        # Botón para mostrar/ocultar contraseña
        self.show_password_var = tk.BooleanVar(value=False)
        show_password_btn = ttk.Checkbutton(parent, 
            text="👁️ Mostrar", 
            variable=self.show_password_var,
            command=self._toggle_password_visibility)
        show_password_btn.grid(row=2, column=2, sticky=tk.W, padx=5, pady=5)
        
        # URL
        ttk.Label(parent, text="URL:").grid(row=3, column=0, sticky=tk.W, padx=5, pady=5)
        self.url_var = tk.StringVar()
        ttk.Entry(parent, textvariable=self.url_var, width=40).grid(row=3, column=1, sticky=tk.W, padx=5, pady=5)
        
        # Notas
        ttk.Label(parent, text="Notas:").grid(row=4, column=0, sticky=tk.W, padx=5, pady=5)
        self.notes_text = scrolledtext.ScrolledText(parent, width=50, height=5)
        self.notes_text.grid(row=4, column=1, sticky=tk.W, padx=5, pady=5)
        
        # Botones de acción de detalles
        button_frame = ttk.Frame(parent)
        button_frame.grid(row=5, column=0, columnspan=3, pady=10)
        
        ttk.Button(button_frame, text="💾 Guardar", command=self._save_entry, width=15).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="🗑️ Eliminar", command=self._delete_entry, width=15).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="🔒 Copiar Contraseña", command=self._copy_password, width=15).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="🔍 Ver URL", command=self._open_url, width=15).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="🎲 Generar Contraseña", command=self._generate_password, width=15).pack(side=tk.LEFT, padx=5)
    
    def _create_stats_frame(self, parent):
        stats_label = ttk.Label(parent, text="📊 Estadísticas:")
        stats_label.pack(side=tk.LEFT, padx=5)
        
        self.total_label = ttk.Label(parent, text="0 entradas")
        self.total_label.pack(side=tk.LEFT, padx=10)
        
        self.empty_label = ttk.Label(parent, text="0 vacías")
        self.empty_label.pack(side=tk.LEFT, padx=10)
    
    def _load_entries(self):
        # Limpiar treeview
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        # Cargar datos
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, title, username, password, url, notes, created_at 
            FROM credentials 
            ORDER BY title
        """)
        
        self.passwords = cursor.fetchall()
        conn.close()
        
        # Actualizar treeview
        for cred in self.passwords:
            id_c, title, username, password, url, notes, created_at = cred
            password_display = "••••••••" if password else ""
            self.tree.insert('', tk.END, values=(id_c, title, username, password_display, url, notes, created_at))
        
        # Actualizar estadísticas
        total = len(self.passwords)
        empty = sum(1 for p in self.passwords if not p[1])
        self.total_label.config(text=f"{total} entradas")
        self.empty_label.config(text=f"{empty} vacías")
    
    def _decrypt_password(self, encrypted_password):
        """Desencripta una contraseña"""
        try:
            if isinstance(encrypted_password, bytes):
                return self.fernet.decrypt(encrypted_password).decode()
            else:
                return self.fernet.decrypt(encrypted_password).decode()
        except Exception as e:
            print(f"Error al desencriptar: {e}")
            return ""
    
    def _on_select(self, event):
        selection = self.tree.selection()
        if selection:
            item = selection[0]
            values = self.tree.item(item, 'values')
            self.selected_id = values[0]
            
            self.title_var.set(values[1])
            self.username_var.set(values[2])
            
            encrypted_password = values[3] if len(values) > 3 and values[3] else ""
            if encrypted_password:
                decrypted_password = self._decrypt_password(encrypted_password)
                self.password_var.set(decrypted_password)
            else:
                self.password_var.set("")
            
            self.password_entry.config(show='*')
            self.show_password_var.set(False)
            
            self.url_var.set(values[4] if len(values) > 4 and values[4] else "")
            self.notes_text.delete('1.0', tk.END)
            self.notes_text.insert('1.0', values[5] if len(values) > 5 and values[5] else "")
            
            if decrypted_password:
                self.preview_label.config(text=f"•••••••• ({len(decrypted_password)} caracteres)")
            else:
                self.preview_label.config(text="••••••••")
    
    def _on_search(self, event=None):
        query = self.search_var.get().lower()
        if not query:
            self._load_entries()
            return
        
        for item in self.tree.get_children():
            values = self.tree.item(item, 'values')
            title = str(values[1]).lower()
            username = str(values[2]).lower()
            
            if query in title or query in username:
                self.tree.see(item)
            else:
                self.tree.hide(item)
    
    def _add_entry(self):
        self.title_var.set("")
        self.username_var.set("")
        self.password_var.set("")
        self.password_entry.config(show='*')
        self.show_password_var.set(False)
        self.url_var.set("")
        self.notes_text.delete('1.0', tk.END)
        self.selected_id = None
        self.preview_label.config(text="••••••••")
        
        messagebox.showinfo("Información", "📝 Modo de agregar entrada")
    
    def _edit_entry(self):
        if self.selected_id:
            messagebox.showinfo("Información", "✏️ Modo de editar entrada")
        else:
            messagebox.showwarning("Advertencia", "🔍 Seleccione una entrada primero")
    
    def _delete_entry(self):
        if self.selected_id:
            if messagebox.askyesno("Confirmar", "🗑️ ¿Estás seguro de eliminar esta entrada?"):
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                cursor.execute("DELETE FROM credentials WHERE id=?", (self.selected_id,))
                conn.commit()
                conn.close()
                self.selected_id = None
                self._load_entries()
                self._clear_details()
                messagebox.showinfo("Éxito", "✅ Entrada eliminada")
        else:
            messagebox.showwarning("Advertencia", "🔍 Seleccione una entrada primero")
    
    def _save_entry(self):
        title = self.title_var.get().strip()
        username = self.username_var.get().strip()
        password = self.password_var.get().strip()
        url = self.url_var.get().strip()
        notes = self.notes_text.get('1.0', tk.END).strip()
        
        if not title:
            messagebox.showwarning("Advertencia", "❌ El título es obligatorio")
            return
        
        if not password:
            messagebox.showwarning("Advertencia", "❌ La contraseña es obligatoria")
            return
        
        encrypted_password = self.fernet.encrypt(password.encode())
        
        old_password = None
        if self.selected_id:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT password FROM credentials WHERE id=?", (self.selected_id,))
            result = cursor.fetchone()
            if result:
                old_password = result[0]
            conn.close()
        
        if self.selected_id and old_password:
            self._add_to_history(self.selected_id, old_password, password)
        
        if self.selected_id:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE credentials 
                SET title=?, username=?, password=?, url=?, notes=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
            """, (title, username, encrypted_password, url, notes, self.selected_id))
            conn.commit()
            conn.close()
            self.selected_id = None
        else:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO credentials (title, username, password, url, notes)
                VALUES (?, ?, ?, ?, ?)
            """, (title, username, encrypted_password, url, notes))
            conn.commit()
            conn.close()
            self.selected_id = cursor.lastrowid
        
        self._load_entries()
        self._clear_details()
        messagebox.showinfo("Éxito", "✅ Entrada guardada")
    
    def _add_to_history(self, credential_id, old_password, new_password):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        encrypted_old = self.fernet.encrypt(old_password.encode())
        encrypted_new = self.fernet.encrypt(new_password.encode())
        
        cursor.execute("""
            INSERT INTO history (credential_id, old_password, new_password)
            VALUES (?, ?, ?)
        """, (credential_id, encrypted_old, encrypted_new))
        
        conn.commit()
        conn.close()
    
    def _clear_details(self):
        self.title_var.set("")
        self.username_var.set("")
        self.password_var.set("")
        self.password_entry.config(show='*')
        self.show_password_var.set(False)
        self.url_var.set("")
        self.notes_text.delete('1.0', tk.END)
        self.selected_id = None
        self.preview_label.config(text="••••••••")
    
    def _hide_details(self):
        self.title_var.set("")
        self.username_var.set("")
        self.password_var.set("")
        self.password_entry.config(show='*')
        self.show_password_var.set(False)
        self.url_var.set("")
        self.notes_text.delete('1.0', tk.END)
        self.selected_id = None
        self.preview_label.config(text="••••••••")
    
    def _generate_password(self):
        generator_window = tk.Toplevel(self.app)
        generator_window.title("🎲 Generador de Contraseñas")
        generator_window.geometry("450x400")
        generator_window.resizable(False, False)
        
        gen_frame = ttk.Frame(generator_window)
        gen_frame.pack(fill=tk.BOTH, padx=20, pady=20)
        
        ttk.Label(gen_frame, text="Generador de Contraseñas Seguras", 
            font=('Segoe UI', 12, 'bold')).pack(pady=(0, 20))
        
        ttk.Label(gen_frame, text="Longitud:").pack(anchor=tk.W, pady=(0, 5))
        length_var = tk.IntVar(value=16)
        length_spinbox = ttk.Spinbox(gen_frame, from_=8, to=64, 
            textvariable=length_var, width=10)
        length_spinbox.pack(anchor=tk.W, pady=(0, 15))
        
        ttk.Label(gen_frame, text="Criterios de Complejidad:", 
            font=('Segoe UI', 10, 'bold')).pack(anchor=tk.W, pady=(0, 10))
        
        self.check_var = {}
        for criterion in self.complexity_criteria:
            var = tk.BooleanVar()
            self.check_var[criterion] = var
            ttk.Checkbutton(gen_frame, 
                text=criterion.capitalize(),
                variable=var).pack(anchor=tk.W, pady=2)
        
        # Botón generar - CORREGIDO
        gen_btn = ttk.Button(gen_frame, text="🎲 Generar Contraseña", 
            command=self._do_generate, width=30)
        gen_btn.pack(pady=15)
        
        result_frame = ttk.Frame(generator_window)
        result_frame.pack(fill=tk.BOTH, padx=20, pady=(0, 20))
        
        result_text = tk.Text(result_frame, height=3, width=60, 
            font=('Courier', 10), state=tk.DISABLED)
        result_text.pack()
        
        ttk.Button(result_frame, text="📋 Copiar", 
            command=self._copy_generated_password).pack(pady=(5, 0))
        
        ttk.Button(result_frame, text="❌ Cancelar", 
            command=generator_window.destroy).pack(pady=(0, 0))
    
    def _do_generate(self):
        length = length_var.get()
        criteria = {k: v.get() for k, v in self.check_var.items()}
        
        chars = ''
        if criteria.get('uppercase'):
            chars += string.ascii_uppercase
        if criteria.get('lowercase'):
            chars += string.ascii_lowercase
        if criteria.get('numbers'):
            chars += string.digits
        if criteria.get('symbols'):
            chars += '!@#$%^&*_+-=[]{}|:;?><'
        
        if not chars:
            messagebox.showwarning("Advertencia", "❌ Seleccione al menos un criterio de complejidad")
            return
        
        password = ''.join(random.choice(chars) for _ in range(length))
        
        result_text = self.app.find_child('result_text')
        if result_text:
            result_text.config(state=tk.NORMAL)
            result_text.delete('1.0', tk.END)
            result_text.insert('1.0', password)
            result_text.config(state=tk.DISABLED)
        
        messagebox.showinfo("Generada", f"🔐 Contraseña generada:\n{password}")
    
    def _copy_generated_password(self):
        result_text = self.app.find_child('result_text')
        password = result_text.get('1.0', tk.END).strip()
        
        if password:
            self.app.clipboard_clear()
            self.app.clipboard_append(password)
            messagebox.showinfo("Copiado", "✅ Contraseña copiada al portapapeles")
    
    def _toggle_password_visibility(self):
        if self.show_password_var.get():
            self.password_entry.config(show='')
        else:
            self.password_entry.config(show='*')
    
    def _copy_password(self):
        if self.password_var.get():
            self.app.clipboard_clear()
            self.app.clipboard_append(self.password_var.get())
            messagebox.showinfo("Copiado", "📋 Contraseña copiada al portapapeles")
    
    def _open_url(self):
        url = self.url_var.get().strip()
        if url:
            try:
                import webbrowser
                webbrowser.open(url)
            except:
                messagebox.showinfo("URL", f"🔗 {url}")
    
    def _show_history(self):
        history_window = tk.Toplevel(self.app)
        history_window.title("📋 Historial de Cambios")
        history_window.geometry("800x500")
        
        history_frame = ttk.Frame(history_window)
        history_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        scrollbar = ttk.Scrollbar(history_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        columns = ('id_credencial', 'fecha', 'password_antigua', 'password_nueva')
        history_tree = ttk.Treeview(history_frame, columns=columns, show='headings',
            yscrollcommand=scrollbar.set)
        
        history_tree.heading('id_credencial', text='ID Credencial')
        history_tree.heading('fecha', text='Fecha')
        history_tree.heading('password_antigua', text='Contraseña Antigua')
        history_tree.heading('password_nueva', text='Contraseña Nueva')
        
        history_tree.column('id_credencial', width=50, anchor=tk.CENTER)
        history_tree.column('fecha', width=150, anchor=tk.CENTER)
        history_tree.column('password_antigua', width=200, anchor=tk.W)
        history_tree.column('password_nueva', width=200, anchor=tk.W)
        
        history_tree.pack(fill=tk.BOTH, expand=True)
        scrollbar.config(command=history_tree.yview)
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT c.id, h.credential_id, h.timestamp, h.old_password, h.new_password
            FROM history h
            INNER JOIN credentials c ON h.credential_id = c.id
            ORDER BY h.timestamp DESC
        """)
        
        for row in cursor.fetchall():
            credential_id, cred_id, timestamp, old_pass, new_pass = row
            
            try:
                old_pass = self.fernet.decrypt(old_pass.encode() if isinstance(old_pass, str) else old_pass).decode()
                new_pass = self.fernet.decrypt(new_pass.encode() if isinstance(new_pass, str) else new_pass).decode()
            except:
                old_pass = old_pass if old_pass else ""
                new_pass = new_pass if new_pass else ""
            
            history_tree.insert('', tk.END, values=(cred_id, timestamp, old_pass, new_pass))
        
        conn.close()
    
    def _exit_app(self):
        if messagebox.askyesno("Salir", "¿Estás seguro de que quieres cerrar la aplicación?"):
            self.app.quit()
    
    def _on_keyboard_shortcut(self, event):
        if self.selected_id:
            for item in self.tree.get_children():
                values = self.tree.item(item, 'values')
                if values and values[0] == self.selected_id:
                    self.username_var.set(values[1] if len(values) > 1 else "")
                    
                    encrypted_password = values[3] if len(values) > 3 and values[3] else ""
                    if encrypted_password:
                        decrypted_password = self._decrypt_password(encrypted_password)
                        self.password_var.set(decrypted_password)
                    else:
                        self.password_var.set("")
                    
                    self.password_entry.config(show='*')
                    self.show_password_var.set(False)
                    
                    self.title_var.set("")
                    self.url_var.set("")
                    self.notes_text.delete('1.0', tk.END)
                    
                    messagebox.showinfo("Credenciales Cargadas", 
                        "👤 Usuario y Contraseña cargados por Ctrl+e")
                    return
    
    def _run(self):
        self._load_entries()
        self.app.mainloop()

if __name__ == "__main__":
    app = PasswordManager()
    app._run()
