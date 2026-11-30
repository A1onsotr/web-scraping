"""Scrapea y guarda en la base de datos.

  python -m scraper.run                                   # todas las categorías registradas, todos los supers
  python -m scraper.run --super santaisabel               # solo una cadena
  python -m scraper.run --super jumbo --categoria carnes-y-pescados
"""
import argparse
import random
import time
from datetime import date

from supdb.categorias import pendientes
from supdb.config import SUPERMERCADOS
from supdb.repositorio import categorias_registradas, guardar

from .descarga import extraccion_pagina


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--super", nargs="+", choices=list(SUPERMERCADOS), help="cadenas (por defecto, todas)")
    ap.add_argument("--categoria", nargs="+", help="slug(s) de la categoría en el sitio (por defecto, las registradas)")
    a = ap.parse_args()

    fecha = date.today().isoformat()                       # una sola vez, antes del loop
    tareas = []
    for sup in (a.super or list(SUPERMERCADOS)):
        cats = a.categoria or categorias_registradas(sup)
        if not cats:
            print(f"[aviso] {sup}: no hay categorías registradas. Agrégalas en config/mapeo_categorias.csv "
                  f"y corre python -m scripts.sync_categorias")
        tareas += [(sup, c) for c in cats]
    random.shuffle(tareas)

    for i, (sup, cat) in enumerate(tareas):
        filas = extraccion_pagina(SUPERMERCADOS[sup]["base_url"], cat)
        guardar(filas, sup, cat, fecha)
        if i < len(tareas) - 1:
            time.sleep(random.uniform(10, 30))

    pend = pendientes()
    if pend:
        print("\n[aviso] Categorías sin clasificar (no aparecen en el dashboard hasta mapearlas en el CSV):")
        for sup, slug in pend:
            print(f"   {sup}/{slug}")


if __name__ == "__main__":
    main()
