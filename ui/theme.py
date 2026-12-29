"""
Tema oscuro con acento teal ("UI Elements") para Crypton Creds.

Reproduce la guia de estilo de referencia con lo que Tkinter permite:
· Fondo azul-negro muy oscuro; paneles y tarjetas apenas mas claros.
· Acento teal en botones, seleccion de filas, foco, sliders y scrollbar.
· Campos de entrada oscuros con borde fino que se ilumina al focarse.
· Rojo coral reservado para acciones peligrosas (p. ej. "Eliminar").

Limitaciones: Tkinter no admite esquinas redondeadas, sombras ni
degradados, y los dialogos nativos (messagebox/filedialog) y la barra de
titulos del gestor de ventanas no se pueden recolorear.

Uso: cada ventana raiz (tk.Tk o Toplevel) llama a `apply_theme()`; es
idempotente y los Toplevel comparten los estilos ttk del interprete raiz.
"""

import tkinter as tk
from tkinter import ttk

# ----- Paleta derivada de la guia de estilo -------------------------------
BG           = "#0d141d"   # fondo general
PANEL        = "#151f2b"   # paneles, cabeceras, barra de estado
CARD         = "#1a2634"   # tarjetas, filas, botones secundarios
INPUT_BG     = "#0a1017"   # interior de campos de entrada
BORDER       = "#2b3b4a"   # bordes sutiles

ACCENT       = "#45c4b0"   # teal principal
ACCENT_HOVER = "#5bd6c3"   # teal al pasar el raton
ACCENT_DOWN  = "#33a996"   # teal pulsado
ON_ACCENT    = "#0d141d"   # texto sobre relleno teal

TEXT         = "#d8e4ea"   # texto principal
TEXT_MUTED   = "#8aa0ad"   # texto secundario / de ayuda

DANGER       = "#e0566b"   # acciones peligrosas / errores
DANGER_HOVER = "#ea6b7e"
DANGER_DOWN  = "#c34557"
ON_DANGER    = "#ffffff"

_MUTED_FONT = ("TkDefaultFont", 9)


def apply_theme(root: tk.Misc) -> ttk.Style:
    """Pinta `root` con el fondo oscuro y registra los estilos ttk."""
    try:
        root.configure(bg=BG)
    except tk.TclError:
        pass
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass  # clam siempre existe en CPython; defensa defensiva

    # ----- Estructura y texto ---------------------------------------------
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=TEXT_MUTED,
                    font=_MUTED_FONT)
    style.configure("Title.TLabel", background=BG, foreground=TEXT,
                    font=("TkDefaultFont", 13, "bold"))
    style.configure("Status.TLabel", background=PANEL, foreground=TEXT_MUTED,
                    font=_MUTED_FONT, padding=(8, 4))
    style.configure("Result.TLabel", background=CARD, foreground=ACCENT,
                    font=("Courier", 13, "bold"))
    style.configure("TLabelframe", background=BG, bordercolor=BORDER,
                    borderwidth=1)
    style.configure("TLabelframe.Label", background=BG, foreground=ACCENT,
                    font=("TkDefaultFont", 10, "bold"))
    style.configure("TSeparator", background=BORDER)

    # ----- Botones: relleno teal (primarios) y contorno (secundarios) -----
    style.configure("TButton", background=ACCENT, foreground=ON_ACCENT,
                    borderwidth=0, focusthickness=2, focuscolor=ACCENT_HOVER,
                    padding=(10, 4))
    style.map("TButton",
              background=[("pressed", ACCENT_DOWN), ("active", ACCENT_HOVER),
                          ("disabled", CARD)],
              foreground=[("disabled", TEXT_MUTED)])
    style.configure("Secondary.TButton", background=PANEL, foreground=ACCENT,
                    bordercolor=ACCENT, borderwidth=1, focusthickness=2,
                    focuscolor=ACCENT_HOVER, padding=(10, 4))
    style.map("Secondary.TButton",
              background=[("pressed", CARD), ("active", BORDER)],
              foreground=[("disabled", TEXT_MUTED)])
    style.configure("Danger.TButton", background=DANGER, foreground=ON_DANGER,
                    borderwidth=0, focusthickness=2, focuscolor=DANGER_HOVER,
                    padding=(10, 4))
    style.map("Danger.TButton",
              background=[("pressed", DANGER_DOWN), ("active", DANGER_HOVER)],
              foreground=[("disabled", TEXT_MUTED)])

    # ----- Campos ----------------------------------------------------------
    style.configure("TEntry", fieldbackground=INPUT_BG, foreground=TEXT,
                    insertcolor=ACCENT, bordercolor=BORDER,
                    lightcolor=INPUT_BG, darkcolor=INPUT_BG, padding=4)
    style.map("TEntry", bordercolor=[("focus", ACCENT)],
              lightcolor=[("focus", ACCENT)], darkcolor=[("focus", ACCENT)])
    style.configure("TSpinbox", fieldbackground=INPUT_BG, foreground=TEXT,
                    insertcolor=ACCENT, arrowcolor=ACCENT, background=CARD,
                    bordercolor=BORDER, lightcolor=INPUT_BG,
                    darkcolor=INPUT_BG, padding=3)
    style.configure("TCombobox", fieldbackground=INPUT_BG, foreground=TEXT,
                    insertcolor=ACCENT, arrowcolor=ACCENT, background=CARD,
                    bordercolor=BORDER, lightcolor=INPUT_BG,
                    darkcolor=INPUT_BG, padding=3)
    style.map("TCombobox", bordercolor=[("focus", ACCENT)],
              fieldbackground=[("readonly", INPUT_BG)])

    # ----- Listas ----------------------------------------------------------
    style.configure("Treeview", background=CARD, fieldbackground=BG,
                    foreground=TEXT, bordercolor=BORDER, borderwidth=0,
                    rowheight=26)
    style.configure("Treeview.Heading", background=PANEL, foreground=ACCENT,
                    bordercolor=BORDER, relief="flat", padding=(6, 5),
                    font=("TkDefaultFont", 10, "bold"))
    style.map("Treeview",
              background=[("selected", ACCENT), ("active", PANEL)],
              foreground=[("selected", ON_ACCENT)])
    style.map("Treeview.Heading", background=[("active", CARD)])

    # ----- Interruptores ---------------------------------------------------
    for w in ("TCheckbutton", "TRadiobutton"):
        style.configure(w, background=BG, foreground=TEXT,
                        indicatordiameter=14, indicatorbackground=INPUT_BG,
                        indicatorcolor=BORDER)
        style.map(w, background=[("active", BG)],
                  indicatorbackground=[("active", INPUT_BG)],
                  indicatorcolor=[("selected", ACCENT),
                                  ("active", ACCENT_HOVER)],
                  foreground=[("active", TEXT)])

    # ----- Sliders, scrollbars y progreso ----------------------------------
    style.configure("TScale", background=BG)
    style.configure("Horizontal.TScale", background=ACCENT,
                    troughcolor=INPUT_BG)
    style.configure("Vertical.TScale", background=ACCENT,
                    troughcolor=INPUT_BG)
    style.configure("TScrollbar", background=CARD, troughcolor=INPUT_BG,
                    arrowcolor=ACCENT, bordercolor=BG, borderwidth=0)
    style.map("TScrollbar", background=[("active", ACCENT)])
    style.configure("TProgressbar", background=ACCENT, troughcolor=INPUT_BG,
                    bordercolor=BORDER)

    return style


def style_text(widget: tk.Text) -> None:
    """Aplica la paleta oscura a un widget `tk.Text` (no admite estilos ttk)."""
    widget.configure(bg=INPUT_BG, fg=TEXT, insertbackground=ACCENT,
                     relief="flat", highlightthickness=1,
                     highlightbackground=BORDER, highlightcolor=ACCENT)


def style_menu(menu: tk.Menu) -> None:
    """Aplica la paleta oscura a un menu (menu o submenú `tk.Menu`).

    En algunos gestores de ventanas (GTK) el sistema ignora estos colores;
    la llamada es inofensiva en todos los casos.
    """
    menu.configure(bg=PANEL, fg=TEXT, activebackground=ACCENT,
                   activeforeground=ON_ACCENT, relief="flat", borderwidth=0)