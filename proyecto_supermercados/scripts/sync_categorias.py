"""Aplica config/mapeo_categorias.csv a la base (crear/reclasificar categorías).   python -m scripts.sync_categorias"""
from supdb.categorias import pendientes, sincronizar


def main():
    sincronizar()
    pend = pendientes()
    print("Mapeo sincronizado.")
    if pend:
        print("Aún sin clasificar (agrégalas al CSV):")
        for sup, slug in pend:
            print(f"   {sup},{slug},,")


if __name__ == "__main__":
    main()
