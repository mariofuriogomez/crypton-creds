from database import DB

db = DB()

def mostrar_menu():
    print("\n" + "="*30)
    print("  GESTOR DE INVENTARIO (MVP)")
    print("="*30)
    print("1. Crear Producto")
    print("2. Listar Productos")
    print("3. Actualizar Stock")
    print("4. Eliminar Producto")
    print("5. Salir")
    print("-" * 30)

def main():
    while True:
        mostrar_menu()
        opcion = input("Selecciona una opción: ").strip()

        if opcion == '1':
            print("\n--- Crear Producto ---")
            nombre = input("Nombre del producto: ")
            precio = float(input("Precio: "))
            stock = int(input("Cantidad en stock: "))
            categoria = input("Categoría (opcional): ") or None
            
            db.crear_producto(nombre, precio, stock, categoria)
            print("Producto creado con éxito.")

        elif opcion == '2':
            print("\n--- Listar Productos ---")
            productos = db.obtener_productos()
            if not productos:
                print("No hay productos en el inventario.")
            else:
                print(f"{id:<4} | {nombre:<15} | {precio:10} | {stock:<5} | {categoria}")
                for p in productos:
                    print(f"{p[0]:<4} | {p[1]:<15} | {p[2]:10} | {p[3]:<5} | {p[4]}")

        elif opcion == '3':
            print("\n--- Actualizar Stock ---")
            nombre = input("Nombre del producto: ")
            nuevo_stock = int(input("Nuevo stock: "))
            filas = db.actualizar_stock(nombre, nuevo_stock)
            if filas > 0:
                print(f"Stock actualizado para: {nombre}")
            else:
                print("Producto no encontrado.")

        elif opcion == '4':
            print("\n--- Eliminar Producto ---")
            nombre = input("Nombre del producto a eliminar: ")
            filas = db.eliminar_producto(nombre)
            if filas > 0:
                print("Producto eliminado.")
            else:
                print("Producto no encontrado.")

        elif opcion == '5':
            print("Saliendo del sistema...")
            break

        else:
            print("Opción no válida.")

if __name__ == "__main__":
    main()
