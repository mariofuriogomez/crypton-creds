import os

# Ruta relativa para que funcione aunque muevas la carpeta
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "inventario.db")

def get_db_path():
    return DB_NAME
