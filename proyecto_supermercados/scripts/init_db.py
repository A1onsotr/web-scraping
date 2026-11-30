"""Crea las tablas y carga el mapeo de categorías.   python -m scripts.init_db"""
from supdb.categorias import pendientes, sincronizar
from supdb.db import engine
from supdb.models import Base


def main():
    Base.metadata.create_all(engine)
    sincronizar()
    print("Base lista. Categorías sin clasificar:", pendientes() or "ninguna")


if __name__ == "__main__":
    main()
