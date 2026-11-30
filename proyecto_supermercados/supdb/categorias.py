"""Normalización de categorías: el CSV config/mapeo_categorias.csv es la fuente de verdad."""
import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import ALIAS_SUPER, RUTA_MAPEO, SUPERMERCADOS
from .db import engine
from .models import CategoriaCanonica as CC, CategoriaSuper as CS, Supermercado


def sincronizar(ruta=RUTA_MAPEO):
    """Crea/actualiza supermercados, categorías canónicas y el mapeo categoría-de-la-tienda -> canónica.
    Se puede correr cuantas veces quieras. No borra nada ni toca los datos ya scrapeados:
    reclasificar una categoría tiene efecto inmediato también sobre el histórico."""
    ruta = Path(ruta)
    with Session(engine) as s, s.begin():
        for slug, d in SUPERMERCADOS.items():
            sup = s.scalar(select(Supermercado).where(Supermercado.slug == slug))
            if sup is None:
                s.add(Supermercado(slug=slug, nombre=d["nombre"], base_url=d["base_url"]))
            else:
                sup.nombre, sup.base_url = d["nombre"], d["base_url"]
        s.flush()
        sup_id = {x.slug: x.id for x in s.scalars(select(Supermercado))}

        with open(ruta, newline="", encoding="utf-8-sig") as f:
            for n, r in enumerate(csv.DictReader(f), start=2):
                sup = r["supermercado"].strip().lower()
                sup = ALIAS_SUPER.get(sup, sup)
                if sup not in sup_id:
                    raise ValueError(f"{ruta.name}, línea {n}: supermercado desconocido '{sup}' (revisa supdb/config.py)")
                origen = r["slug_origen"].strip()
                slug_c = (r.get("categoria_canonica") or "").strip()
                nombre_c = (r.get("nombre_canonica") or "").strip()
                canon = None
                if slug_c:                                  # vacío = a propósito sin clasificar
                    canon = s.scalar(select(CC).where(CC.slug == slug_c))
                    if canon is None:
                        canon = CC(slug=slug_c, nombre=nombre_c or slug_c.replace("-", " ").capitalize())
                        s.add(canon)
                        s.flush()
                    elif nombre_c:
                        canon.nombre = nombre_c
                cs = s.scalar(select(CS).where(CS.supermercado_id == sup_id[sup], CS.slug_origen == origen))
                if cs is None:
                    s.add(CS(supermercado_id=sup_id[sup], slug_origen=origen,
                             categoria_canonica_id=canon.id if canon else None))
                else:
                    cs.categoria_canonica_id = canon.id if canon else None


def pendientes():
    """[(supermercado, slug_origen)] de categorías que ya existen en la base pero no tienen canónica."""
    with Session(engine) as s:
        return [tuple(x) for x in s.execute(
            select(Supermercado.slug, CS.slug_origen).select_from(CS)
            .join(Supermercado, Supermercado.id == CS.supermercado_id)
            .where(CS.categoria_canonica_id.is_(None)).order_by(Supermercado.slug, CS.slug_origen))]
