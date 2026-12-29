"""
Punto de entrada de Crypton Creds.

Abre la ventana de inicio de sesión (desbloquea la última base de datos
usada, o crea una en el primer arranque) y lanza la ventana principal.
Si el usuario bloquea la sesión o cambia de base de datos desde dentro,
se vuelve a mostrar la pantalla de inicio de sesión.

Con `--api` la ventana principal arranca con el servidor de la API local
activado (127.0.0.1), para que otras apps puedan integrarse.
"""

import argparse

from i18n import init as init_i18n, t
from ui.login import LoginWindow
from ui.main_window import AppWindow, request_existing_background


def main() -> None:
    init_i18n()  # activa el idioma guardado antes de crear cualquier ventana
    parser = argparse.ArgumentParser(description=t("cli.description"))
    parser.add_argument("--api", action="store_true", help=t("cli.api_help"))
    args = parser.parse_args()

    # Si ya hay una instancia en segundo plano (ventana cerrada pero proceso
    # vivo), se le pide restaurar su ventana y este arranque termina.
    if request_existing_background():
        print(t("main.bg_restore"))
        return
    vault = LoginWindow.run()
    while vault is not None:
        window = AppWindow(vault, start_api=args.api)
        mode = window.run()
        if mode == "lock":
            # Reabrir la misma base de datos pidiendo la contraseña maestra.
            vault = LoginWindow.run(preset_path=vault.path)
        elif mode == "switch_db":
            # Abrir/crear otra base de datos elegida desde la ventana principal.
            vault = LoginWindow.run(preset_path=window.switch_path)
        elif mode == "relaunch":
            # Cambio de idioma: se recrea la ventana con la base ya abierta.
            continue
        else:
            vault = None


if __name__ == "__main__":
    main()