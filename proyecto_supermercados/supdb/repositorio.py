"""Escritura de los datos scrapeados (reemplaza a guardar() de los parquet)."""
from datetime import date

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import engine, insertar
from .models import CategoriaCanonica, CategoriaSuper, Precio, Producto, Supermercado

LOTE = 1000


def _txt(x):
    return None if x is None or pd.isna(x) else str(x)


def _int(x):
    return None if x is None or pd.isna(x) else int(x)


def _fecha(f):
    return date.fromisoformat(f) if isinstance(f, str) else f


def obtener_categoria_super(s, super_slug, slug_origen):
    """Devuelve la categoría del supermercado; si es nueva la registra.
    Si ya existe una canónica con el mismo slug, la enlaza sola; si no, queda sin clasificar (NULL)."""
    sup = s.scalar(select(Supermercado).where(Supermercado.slug == super_slug))
    if sup is None:
        raise ValueError(f"Supermercado desconocido: '{super_slug}'. Agrégalo en supdb/config.py y corre "
                         f"python -m scripts.sync_categorias")
    cs = s.scalar(select(CategoriaSuper).where(CategoriaSuper.supermercado_id == sup.id,
                                               CategoriaSuper.slug_origen == slug_origen))
    if cs is None:
        canon = s.scalar(select(CategoriaCanonica).where(CategoriaCanonica.slug == slug_origen))
        cs = CategoriaSuper(supermercado_id=sup.id, slug_origen=slug_origen,
                            categoria_canonica_id=canon.id if canon else None)
        s.add(cs)
        s.flush()
    return cs


def categorias_registradas(super_slug):
    """Categorías (slug de origen) registradas para un supermercado: es la lista que se scrapea."""
    with Session(engine) as s:
        return list(s.scalars(
            select(CategoriaSuper.slug_origen)
            .join(Supermercado, Supermercado.id == CategoriaSuper.supermercado_id)
            .where(Supermercado.slug == super_slug).order_by(CategoriaSuper.slug_origen)))


def guardar(filas, super_slug, categoria, fecha):
    """Guarda las filas de una categoría en una fecha. Todo o nada (una transacción).
    - Misma fecha y categoría: actualiza (sin duplicados).
    - Fecha nueva: agrega observaciones; el histórico no se toca.
    - filas vacías: no escribe nada y conserva lo anterior.
    Devuelve la cantidad de productos guardados."""
    if not filas:
        print(f"{super_slug}/{categoria}: sin datos, no se guarda")
        return 0
    f = _fecha(fecha)
    unicos = {}                                    # un producto una sola vez por lote (el último gana)
    for r in filas:
        clave = _txt(r.get("sku")) or _txt(r.get("url")) or _txt(r.get("nombre"))
        if clave:
            unicos[clave[:500]] = r
    items = list(unicos.items())

    with Session(engine) as s, s.begin():
        cs = obtener_categoria_super(s, super_slug, categoria)
        for i in range(0, len(items), LOTE):
            lote = items[i:i + LOTE]
            ins = insertar(Producto).values([
                dict(supermercado_id=cs.supermercado_id, sku=k, nombre=_txt(r.get("nombre")),
                     marca=_txt(r.get("marca")), url=_txt(r.get("url"))) for k, r in lote])
            ins = ins.on_conflict_do_update(
                index_elements=["supermercado_id", "sku"],
                set_=dict(nombre=func.coalesce(ins.excluded.nombre, Producto.nombre),
                          marca=func.coalesce(ins.excluded.marca, Producto.marca),
                          url=func.coalesce(ins.excluded.url, Producto.url)))
            ids = {sku: pid for pid, sku in s.execute(ins.returning(Producto.id, Producto.sku))}

            obs = insertar(Precio).values([
                dict(producto_id=ids[k], categoria_super_id=cs.id, fecha=f, precio=_int(r.get("precio")),
                     precio_antes=_int(r.get("precio_antes")), cantidad=_txt(r.get("cantidad")),
                     precio_x_kg=_int(r.get("precio_x_kg")), categoria_ruta=_txt(r.get("categoria")))
                for k, r in lote])
            obs = obs.on_conflict_do_update(
                index_elements=["producto_id", "categoria_super_id", "fecha"],
                set_=dict(precio=obs.excluded.precio, precio_antes=obs.excluded.precio_antes,
                          cantidad=obs.excluded.cantidad, precio_x_kg=obs.excluded.precio_x_kg,
                          categoria_ruta=obs.excluded.categoria_ruta, actualizado_en=func.now()))
            s.execute(obs)
    print(f"{super_slug}/{categoria}: {len(items)} productos -> base de datos ({f})")
    return len(items)
