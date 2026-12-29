# 🔐 Crypton Creds

Gestor de credenciales de escritorio escrito en Python con Tkinter.
Almacena usuarios, contraseñas, URLs y notas en una base de datos local
cifrada (`.ccdb`).

## Características

- **Cifrado**: Fernet (AES-128-CBC + HMAC-SHA256) vía la librería `cryptography`.
- **Derivación de clave**: PBKDF2-HMAC-SHA256 con 480.000 iteraciones y salt aleatorio.
- **Grupos anidados**: organiza las entradas en una jerarquía de grupos.
- **Búsqueda**: filtro instantáneo sobre título, usuario, URL y notas.
- **Historial de contraseñas**: cada cambio de contraseña archiva la anterior.
- **Generador de contraseñas**: CSPRNG (`secrets`), con criterios configurables y estimación de entropía.
- **Portapapeles seguro**: el texto copiado se limpia automáticamente (30 s por defecto; configurable o desactivable).
- **Bloqueo por inactividad**: se bloquea la sesión tras 5 minutos sin actividad (configurable o desactivable).
- **Preferencias** (menú *Herramientas → Preferencias…* o `Ctrl+,`): bloqueo por inactividad, limpieza del portapapeles, criterios del generador y arranque automático de la API local. Se guardan en `~/.config/crypton-creds/config.json`.
- **Importación/exportación CSV** (con aviso: el CSV no va cifrado).

## Formato `.ccdb`

El archivo de base de datos es un único blob con este encabezado:

```
CCDB1 | <salt base64> | <token Fernet del JSON {grupos, entradas}>
```

Todo el JSON interno (grupos, entradas e historiales) viaja cifrado con Fernet;
la clave Fernet se deriva de la contraseña maestra con PBKDF2.

## Uso

```bash
pip install -r requirements.txt
python main.py
```

## Desarrollo

```bash
python3 -m unittest discover -v
```

Los guardados de la base de datos se escriben de forma atómica con permisos
`600` y generan copias de seguridad cifradas en `.backups/` con permisos `700`.

1. La primera vez, indica la ruta del archivo `.ccdb` y una contraseña maestra
   (se pide confirmación) para crear la base de datos.
2. Las siguientes veces, introduce la contraseña maestra para desbloquearla.
3. Atajos: `Ctrl+N` nueva entrada · `Ctrl+F` buscar · `Ctrl+L` bloquear ·
   `Ctrl+,` preferencias. Doble clic sobre una entrada para editarla; clic
   derecho para el menú contextual.

## Estructura

```
main.py               # Punto de entrada (--api activa la API local)
core/crypto.py        # Derivación PBKDF2 + cifrado/descifrado Fernet
core/vault.py         # Modelo de datos, CRUD, historial, CSV
core/generator.py     # Generador de contraseñas y etiqueta de fuerza
core/clipboard.py     # Copia con limpieza automática
core/api.py           # API local HTTP (127.0.0.1) para otras apps
ui/login.py           # Ventana de creación/desbloqueo
ui/main_window.py     # Ventana principal
ui/dialogs.py         # Diálogos de entrada, generador e historial
ui/settings_dialog.py # Diálogo de preferencias
ui/pairing_dialog.py  # Diálogo de aprobación de apps para la API
legacy/               # Código antiguo de referencia (no se usa)
```

## API local (integración con otras apps)

`python main.py --api` (o *Herramientas → Activar API local…*) arranca un
servidor HTTP que escucha **solo en 127.0.0.1** con puerto aleatorio. Su
puerto se publica en `~/.config/crypton-creds/api.json` (chmod 600).

Flujo de uso:

1. **Emparejamiento**: la app envía `POST /pair` con `{"client_name": "..."}`.
   La GUI muestra un diálogo de aprobación; si la apruebas, la app recibe un
   token (máximo 8 apps; se rechaza solo si no respondes en 60 s).
2. **Peticiones** con la cabecera `X-API-Token: <token>`:
   - `POST /search` `{"query": "..."}` → resumen de entradas (sin contraseñas).
   - `GET /entry/<id>` → credencial completa de una entrada.
   - `POST /generate` `{"length": 20, "digits": true, ...}` → contraseña generada.
   - `GET /status`, `GET /clients`, `POST /revoke` (retira el token propio).
3. El servidor se detiene y los tokens se olvidan al bloquear o salir.

Seguridad: solo loopback, aprobación manual por app, tokens aleatorios en
memoria, sin cabeceras CORS (los navegadores no pueden leer las respuestas),
verificación del encabezado Host (anti DNS-rebinding), rate limit de 60
peticiones/min por token y cuerpo máximo de 4 KB. **No** expone escritura,
autotype, portapapeles ni CSV.

> La seguridad real depende de tu contraseña maestra: elige una larga y única.
> No olvides la contraseña maestra — sin ella la base de datos es irrecuperable.