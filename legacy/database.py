import sqlite3
from models import CREATE_PRODUCTS_TABLE, CREATE_CATEGORIES_TABLE
from db_config import get_db_path

class DB:
    def __init__(self):
        self.path = get_db_path()
        self.init_db()

    def init_db(self):
        """Inicializa la base de datos creando las tablas si no existen"""
        with sqlite3.connect(self.path) as conn:
            conn.executescript(CREATE_PRODUCTS_TABLE)
            conn.executescript(CREATE_CATEGORIES_TABLE)

    # --- OPERACIONES DE PRODUCTOS ---

    def crear_producto(self, nombre, precio, stock, categoria=None):
        with sqlite3.connect(self.path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO productos (nombre, precio, stock, categoria) VALUES (?, ?, ?, ?)",
                (nombre, precio, stock, categoria)
            )
            conn.commit()
            return cursor.lastrowid

    def obtener_productos(self):
        with sqlite3.connect(self.path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM productos")
            return cursor.fetchall()

    def actualizar_stock(self, nombre, nuevo_stock):
        # Usamos LIKE para el nombre por si hay espacios, idealmente usaría un ID
        with sqlite3.connect(self.path) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE productos SET stock = ? WHERE nombre = ?", (nuevo_stock, nombre))
            conn.commit()
            return cursor.rowcount

    def eliminar_producto(self, nombre):
        with sqlite3.connect(self.path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM productos WHERE nombre = ?", (nombre,))
            conn.commit()
            return cursor.rowcount

    # --- OPERACIONES DE CATEGORÍAS ---
    
    def obtener_categorias(self):
        with sqlite3.connect(self.path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT nombre FROM categorias")
            return cursor.fetchall()
