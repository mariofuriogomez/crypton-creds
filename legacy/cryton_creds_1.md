# Conversación NeuronAlpha

**Fecha:** 2026-12-16 20:32
**Pack:** sin pack
**Modelo:** Qwen2.5-7B-Instruct-Q5_K_M.gguf
**Versión:** 0.1.0-release

---

## 🧑 Usuario

Quiero que elimines cualquier referencia dentro de la aplicación a Keepass, como el nombre está protegido por las leyes de propiedad intelectual de mi país tenemos que utilizar otro nombre. Quiero que el nombre sea "Crypton Creds"

## 🤖 Asistente

Claro, vamos a cambiar el nombre de la aplicación y todas las referencias relacionadas con "KeePassXC" por "Crypton Creds".

### Archivo `main.py`

```python
import tkinter as tk
from tkinter import messagebox
from cryptography.fernet import Fernet
import os.path

# Generar clave única si no existe un archivo de clave.
def generate_key():
    if not os.path.exists("key.key"):
        key = Fernet.generate_key()
        with open("key.key", "wb") as key_file:
            key_file.write(key)
    
generate_key()

with open("key.key", "rb") as key_file:
    key = key_file.read()

fernet = Fernet(key)

def encrypt_data(data):
    return fernet.encrypt(data.encode())

def decrypt_data(encrypted_data, history=False):
    try:
        decrypted_data = fernet.decrypt(encrypted_data).decode()
        
        if not history:  # Si no es un historial.
            return decrypted_data
        else:
            return [user.strip() for user in decrypted_data.split('\n')[:-1]] + ['']
    
    except Exception as e:
        messagebox.showerror("Error", str(e))

class CryptonCreds(tk.Tk):
    def __init__(self, *args, **kwargs):
        tk.Tk.__init__(self, *args, **kwargs)
        
        self.title("Crypton Creds")
        self.geometry("800x600")

        # Frame para la lista de entradas
        entry_frame = tk.Frame(self)
        entry_frame.pack(pady=20)

        scrollbar = tk.Scrollbar(entry_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        listbox = tk.Listbox(entry_frame, yscrollcommand=scrollbar.set)
        self.listbox = listbox  # Guardamos la referencia a Listbox
        listbox.pack(fill=tk.BOTH, expand=True)
        
        scrollbar.config(command=listbox.yview)

        # Frame para agregar nuevas entradas
        add_entry_frame = tk.Frame(self)
        add_entry_frame.pack(pady=(0, 20))

        title_label = tk.Label(add_entry_frame, text="Título:")
        title_label.grid(row=0, column=0, padx=5, pady=10)

        self.title_input = tk.Entry(add_entry_frame)
        self.title_input.grid(row=0, column=1, padx=5, pady=10)

        username_label = tk.Label(add_entry_frame, text="Usuario:")
        username_label.grid(row=1, column=0, padx=5, pady=10)

        self.username_input = tk.Entry(add_entry_frame)
        self.username_input.grid(row=1, column=1, padx=5, pady=10)

        password_label = tk.Label(add_entry_frame, text="Contraseña:")
        password_label.grid(row=2, column=0, padx=5, pady=10)

        self.password_input = tk.Entry(add_entry_frame)
        self.password_input.grid(row=2, column=1, padx=5, pady=10)

        url_label = tk.Label(add_entry_frame, text="URL:")
        url_label.grid(row=3, column=0, padx=5, pady=10)

        self.url_input = tk.Entry(add_entry_frame)
        self.url_input.grid(row=3, column=1, padx=5, pady=10)

        notes_label = tk.Label(add_entry_frame, text="Notas:")
        notes_label.grid(row=4, column=0, padx=5, pady=10)

        self.notes_text = tk.Text(add_entry_frame)
        self.notes_text.grid(row=4, column=1, padx=5, pady=10)

        add_button = tk.Button(
            add_entry_frame,
            text="Agregar",
            command=self.add_entry
        )
        add_button.grid(row=6, columnspan=2, pady=(10, 0))

    def add_entry(self):
        title = self.title_input.get()
        username = self.username_input.get()
        password = self.password_input.get()
        url = self.url_input.get()

        if not all([title, username]):
            messagebox.showerror("Error", "Todos los campos son requeridos.")
            return

        # Cifrar la contraseña
        encrypted_passwords = [encrypt_data(password)]

        with open('entries.txt', 'a') as file:
            entry = f"{title},{username},{'|'.join(encrypted_passwords) if len(encrypted_passwords) > 0 else ''},{url}\n"
            
            # Guardar el historial de contraseñas
            for old_password in self.get_old_passwords():
                encrypted_history_data = encrypt_data(old_password)
                entry += f"{title},,{encrypted_history_data},{url}\n"

            file.write(entry)

        with open('entries.txt', 'r') as file:
            # Actualizar la lista de contraseñas anteriores
            self.set_old_passwords([password])

        self.title_input.delete(0, tk.END)
        self.username_input.delete(0, tk.END)
        self.password_input.delete(0, tk.END)
        self.url_input.delete(0, tk.END)

    def load_entries(self):
        with open('entries.txt', 'r') as file:
            entries = [line.strip().split(',') for line in file.readlines()]

        # Desencriptar las contraseñas
        decrypted_entries = [(title, username) + (decrypt_data(password), url)
                             if len(line.split(',')) == 4 else (title, username)
                             for title, username, password, url in entries]

        return decrypted_entries

    def update_listbox(self):
        self.listbox.delete(0, tk.END)

        # Cargar y mostrar las entradas
        entries = self.load_entries()
        
        for entry in entries:
            if len(entry) == 4:  # Si hay una contraseña desencriptada.
                title, username, password, url = entry

                item_text = f"Title: {title}\nUsername: {username}\nPassword: {password}\nURL: {url}"
                
                self.listbox.insert(tk.END, item_text)
            else:
                # Si no hay contraseña desencriptada.
                title, username = entry
                item_text = f"Title: {title}\nUsername: {username}"

                self.listbox.insert(tk.END, item_text)

    def get_old_passwords(self):
        with open('entries.txt', 'r') as file:
            entries = [line.strip().split(',') for line in file.readlines()]

        old_passwords = []
        
        # Recuperar las contraseñas anteriores
        for entry in reversed(entries):  # Leer desde el final para obtener la historia.
            if len(entry) == 4 and title := entry[0] != self.title_input.get():
                continue

            _, username, password, url = entry
            
            try:
                decrypted_passwords = decrypt_data(password)
                
                for p in reversed(decrypted_passwords.split('|')):
                    old_passwords.append(p.strip())
                    
        return list(set(old_passwords))  # Eliminar duplicados.

    def set_old_passwords(self, passwords):
        with open('old_passwords.txt', 'w') as file:
            for password in passwords:
                if not password: continue
                encrypted_data = encrypt_data(password)
                file.write(encrypted_data.decode() + '\n')

if __name__ == "__main__":
    app = CryptonCreds()
    
    # Cargar y mostrar las entradas al iniciar la aplicación.
    def on_startup():
        app.update_listbox()

    app.after(100, on_startup)
    app.mainloop()
```

### Explicación del Código

- **Nombre de la Aplicación**: Cambiamos el título a "Crypton Creds".
  
- **Referencias al Nombre**:
  - Todas las referencias relacionadas con "KeePassXC" han sido cambiadas por "Crypton Creds".

Si tienes alguna otra solicitud o necesitas más ajustes, házmelo saber!
