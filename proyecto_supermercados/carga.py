"""Capa de datos: lee de PostgreSQL y calcula las tablas del dashboard (solo pandas).

Las categorias son las CANONICAS (config/mapeo_categorias.csv): 'botilleria' (Santa Isabel) y
'licores-bebidas-y-aguas' (Jumbo) llegan aqui ya unidas. Una categoria nueva aparece sola en cuanto
se mapea en el CSV y se sincroniza; no hay que tocar este archivo."""
import re
import time
import unicodedata
from functools import lru_cache

import numpy as np
import pandas as pd
from sqlalchemy import func, select

from supdb.db import engine
from supdb.models import CategoriaCanonica as CC, CategoriaSuper as CS, Precio, Producto, Supermercado

SUPERS = ["Jumbo", "Santa Isabel"]
TITULOS = {"botilleria": "Botillería"}                  # se completa con los nombres de la base


_PACK = re.compile(r"\bpack\s+(?:de\s+)?(\d+)\b(?!\s*(?:cc|ml|lts?|l|kgs?|grs?|g)\b)\s*(?:un\.?|unid\.?|unidades?)?\s*", re.I)
_GRAD = re.compile(r"(\d+(?:[.,]\d+)?)\s*[°º]")
# [multiplicador x] numero unidad [x multiplicador]   ->  '6 x 350 cc', '1 L x 6', '750 cc'
_TAM = re.compile(r"(?<![\d.,])(?:(\d+)\s*[xX]\s*)?(\d+(?:[.,]\d+)?)\s*(cc|ml|lts?|litros?|l|kgs?|grs?|g)\b(?:\s*[xX]\s*(\d+)\b)?", re.I)
_UNI = {"cc": "cc", "ml": "ml", "l": "L", "lt": "L", "lts": "L", "litro": "L", "litros": "L",
        "g": "g", "gr": "g", "grs": "g", "kg": "kg", "kgs": "kg"}


def _num(x):
    return f"{float(x):g}".replace(".", ",")


def limpiar(nombre, url=None, k=40):
    """'Pack 18 un. Cerveza Sol Lager 4.5° 330 cc' -> ('Cerveza Sol Lager', '18 × 330 cc · 4,5°', 5.94, 'L').
    Devuelve nombre corto, formato legible, contenido total en L o kg (NaN si no es seguro) y su unidad.
    Se usa `nombre` y no la URL: la URL pierde tildes, pega unidades ('4-5g' era 4,5°) y viene cortada."""
    n = str(nombre) if pd.notna(nombre) and str(nombre).strip() else ""
    if not n and pd.notna(url):
        n = " ".join(str(url).strip("/").split("/")[0].split("-")[:-1]).capitalize()
    extra = "+" in n                                   # packs con regalo/miniaturas: el contenido no es solo el principal
    pack, gr = _PACK.search(n), None
    r = _PACK.sub("", n, 1)
    gr = _GRAD.search(r)
    r = _GRAD.sub("", r)
    tams = list(_TAM.finditer(r))
    r = _TAM.sub("", r)
    r = re.sub(r"\s+", " ", r).strip(" +-,.")
    r = re.sub(r"(\s\+)+$", "", re.sub(r"(?:\s[xX])+$", "", r))
    corto = r if len(r) <= k else re.sub(r"\s*\+\s*\d*$", "", r[:k].rsplit(" ", 1)[0]) + "…"
    f, cant, um = "", np.nan, ""
    if tams:
        t = tams[0]
        u = _UNI[t.group(3).lower()]
        mult = (int(pack.group(1)) if pack else 1) * int(t.group(1) or 1) * int(t.group(4) or 1)
        f = (f"{mult} × " if mult > 1 else "") + f"{_num(t.group(2).replace(',', '.'))} {u}"
        um = "kg" if u in ("g", "kg") else "L"
        if len(tams) == 1 and not extra:
            cant = mult * float(t.group(2).replace(",", ".")) / (1000 if u in ("cc", "ml", "g") else 1)
        else:
            f += " + otros"
    elif pack:
        f = f"Pack {pack.group(1)}"
    if gr:
        f = (f + " · " if f else "") + _num(gr.group(1).replace(",", ".")) + "°"
    return corto or "Sin nombre", f, cant, um


def titulo(slug):
    return TITULOS.get(slug, slug.replace("-", " ").capitalize())


def _norm(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


def _leer_bd():
    """Ultima fecha de cada (cadena, categoria canonica). Devuelve (DataFrame, raices) y actualiza TITULOS."""
    ult = (select(CS.supermercado_id.label("sid"), CS.categoria_canonica_id.label("cid"),
                  func.max(Precio.fecha).label("f"))
           .select_from(CS).join(Precio, Precio.categoria_super_id == CS.id)
           .where(CS.categoria_canonica_id.is_not(None))
           .group_by(CS.supermercado_id, CS.categoria_canonica_id).subquery())
    q = (select(Supermercado.nombre.label("super"), CC.slug.label("cat"), Precio.fecha.label("fecha_arch"),
                Producto.sku, Producto.nombre, Producto.marca, Producto.url,
                Precio.categoria_ruta.label("categoria"), Precio.precio, Precio.precio_antes,
                Precio.cantidad, Precio.precio_x_kg)
         .select_from(Precio)
         .join(Producto, Producto.id == Precio.producto_id)
         .join(CS, CS.id == Precio.categoria_super_id)
         .join(CC, CC.id == CS.categoria_canonica_id)
         .join(Supermercado, Supermercado.id == CS.supermercado_id)
         .join(ult, (ult.c.sid == CS.supermercado_id) & (ult.c.cid == CS.categoria_canonica_id)
               & (ult.c.f == Precio.fecha)))
    with engine.connect() as con:
        df = pd.read_sql(q, con)
        cats = con.execute(select(CS.slug_origen, CC.slug, CC.nombre).select_from(CS)
                           .join(CC, CC.id == CS.categoria_canonica_id)).all()
    raices = set()
    for origen, slug, nombre in cats:                     # nombres que cada sitio pone como categoria raiz
        raices |= {_norm(origen.replace("-", " ")), _norm(slug.replace("-", " ")), _norm(nombre)}
        TITULOS[slug] = nombre
    return df, raices


def cargar():
    """Deja la fecha mas reciente de cada super y categoria canonica, sin productos repetidos."""
    try:
        df, raices = _leer_bd()
    except Exception as e:
        print(f"[aviso] No pude leer la base de datos ({type(e).__name__}: {str(e)[:150]}): usando DEMO.")
        df, raices = pd.DataFrame(), set()
    demo = df.empty
    if demo:
        print("[aviso] No hay datos en la base (o no hay categorias mapeadas): usando DEMO.")
        partes = []
        for sup, cat, fecha, d in _demo():
            d["super"], d["cat"], d["fecha_arch"] = sup, cat, fecha
            partes.append(d)
            raices.add(_norm(cat))
        df = pd.concat(partes, ignore_index=True)
    df["fecha_arch"] = df.fecha_arch.astype(str)
    if not demo:
        print("[datos] leidos desde la base de datos:")
        for (sp, ct, fe), n in df.groupby(["super", "cat", "fecha_arch"]).size().items():
            print(f"   {sp:<13} {ct:<28} {fe}  {n} filas")
    for c in ("sku", "url", "nombre", "marca", "categoria", "precio", "precio_antes", "precio_x_kg"):
        if c not in df.columns:
            df[c] = np.nan
    df["marca"] = df["marca"].astype("string")
    df = df[df.fecha_arch == df.groupby(["super", "cat"]).fecha_arch.transform("max")].copy()
    for c in ("precio", "precio_antes", "precio_x_kg"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    res = [limpiar(n, u) for n, u in zip(df.nombre, df.url)]
    df["nombre_corto"], df["formato"] = [r[0] for r in res], [r[1] for r in res]
    df["cant"], df["um"] = np.array([r[2] for r in res], dtype=float), [r[3] for r in res]
    df["cant_estado"] = np.where(df.cant.notna(), "ok", "ilegible")     # contenido segun el NOMBRE (se ignora la columna cantidad)
    df["precio_u"] = np.where(df.cant > 0, df.precio / df.cant, np.nan)
    print("[contenido]", df.cant_estado.value_counts().to_dict(), "(ok = contenido leido del nombre)")
    df["marca_n"] = [_norm(m) if pd.notna(m) else "" for m in df.marca]
    df["busca"] = [_norm(f"{a} {b} {c}") for a, b, c in zip(df.nombre.fillna(""), df.categoria.fillna(""), df.marca.fillna(""))]
    df["clave"] = df.sku.fillna(df.url).fillna(df.nombre)
    df["en_oferta"] = df.precio_antes > df.precio
    df["dto"] = np.where(df.en_oferta, (1 - df.precio / df.precio_antes) * 100, np.nan)
    df["subcat"] = [_subcat(c, raices) for c in df.categoria]
    df = df.drop_duplicates(["super", "cat", "clave"]).reset_index(drop=True)
    df.attrs["demo"] = demo
    return df


def _demo():
    """Datos INVENTADOS para probar sin parquet. Cada tipo solo lleva marcas y formatos que existen en la vida real,
    y cada combinacion (tipo, marca, formato) aparece una sola vez por cadena."""
    rng = np.random.default_rng(7)
    cfg = {  # tipo: (precio base $, marcas, formatos)
        "lacteos": {"Leche Entera": (1100, ["Colun", "Soprole", "Loncoleche", "Surlat"], ["1 L"]),
                    "Yogurt Batido Frutilla": (500, ["Soprole", "Colun", "Danone", "Chiprodal"], ["120 g", "165 g", "1 kg"]),
                    "Yogurt Griego Natural": (800, ["Danone", "Soprole", "Oikos"], ["120 g", "150 g"]),
                    "Queso Gouda Laminado": (2500, ["Colun", "Soprole", "Quillayes"], ["200 g", "400 g"]),
                    "Mantequilla con Sal": (2200, ["Colun", "Soprole", "Surlat"], ["125 g", "250 g"]),
                    "Crema Natural": (1300, ["Colun", "Soprole", "Surlat"], ["200 g"])},
        "botilleria": {"Cerveza Lager": (900, ["Cristal", "Escudo", "Becker", "Royal Guard"], ["330 cc", "350 cc", "710 cc", "1 L"]),
                       "Cerveza IPA": (1300, ["Kunstmann", "Austral", "Szot"], ["330 cc", "355 cc", "500 cc"]),
                       "Vino Cabernet Sauvignon": (4500, ["Concha y Toro", "Santa Rita", "Undurraga", "Casillero del Diablo"], ["750 cc"]),
                       "Pisco Reservado": (6500, ["Capel", "Mistral", "Alto del Carmen"], ["350 cc", "750 cc", "1 L"]),
                       "Ron Añejo": (9000, ["Havana Club", "Flor de Caña"], ["750 cc", "1 L"]),
                       "Whisky 12 Años": (18000, ["Johnnie Walker", "Chivas Regal", "Ballantine's"], ["750 cc", "1 L"]),
                       "Agua Mineral": (800, ["Vital", "Cachantun", "Benedictino"], ["500 cc", "1,6 L", "2 L"])},
        "despensa": {"Arroz Grado 1": (1400, ["Tucapel", "Miraflores", "Great Value"], ["1 kg", "5 kg"]),
                     "Fideos Spaghetti": (1100, ["Lucchetti", "Carozzi", "Great Value"], ["400 g", "1 kg"]),
                     "Aceite de Maravilla": (2800, ["Chef", "Belmont", "Natura"], ["900 cc", "1 L"]),
                     "Atún en Agua": (1700, ["Van Camp's", "Robinson Crusoe", "Isadora"], ["170 g"]),
                     "Azúcar Granulada": (1200, ["Iansa", "Great Value", "Cuisine&Co"], ["1 kg", "5 kg"])}}
    out = []
    for cat, tipos in cfg.items():
        filas = []
        for tipo, (p0, marcas, tams) in tipos.items():
            for m in marcas:
                for z in tams:
                    f = float(z.split()[0].replace(",", ".")) / (1000 if z.endswith(("cc", "g")) and not z.endswith("kg") else 1)
                    filas.append({"tipo": tipo, "marca": m, "tam": z, "p0": round(p0 * (0.4 + 0.6 * f ** .5) * rng.uniform(.85, 1.2), -1)})
                    if tipo.startswith("Cerveza") and z in ("330 cc", "350 cc"):          # tambien en pack de 6
                        filas.append({"tipo": tipo, "marca": m, "tam": z, "pack": 6, "p0": round(p0 * 5.2 * rng.uniform(.85, 1.1), -1)})
        b = pd.DataFrame(filas)
        b["pack"] = b["pack"].fillna(0).astype(int) if "pack" in b else 0
        b["sku"] = [f"{cat[:3]}{i:05d}" for i in range(len(b))]
        b["nombre"] = [f"{'Pack %d un. ' % q if q else ''}{t} {m} {z}" for q, t, m, z in zip(b.pack, b.tipo, b.marca, b.tam)]
        b["categoria"] = [f"{cat.capitalize()} / {t.split()[0]} / {t}" for t in b.tipo]
        for sup, k in (("Jumbo", 0), ("Santa Isabel", 1)):
            d = b.sample(frac=.75 if k else .85, random_state=k + 3).copy()
            d["precio_antes"] = d.p0 * np.exp(rng.normal(0, .05, len(d)) + (0 if k else .03))
            d["precio"] = d.precio_antes.round(-1)
            of = rng.random(len(d)) < (.22 if k else .15)
            d.loc[of, "precio"] = (d.precio_antes[of] * rng.uniform(.6, .92, of.sum())).round(-1)
            d.loc[~of, "precio_antes"] = np.nan
            d["precio_x_kg"] = np.nan
            d["url"] = "/" + d.nombre.str.lower().str.replace(r"[^a-z0-9]+", "-", regex=True) + "-" + d.sku + "/p"
            out.append((sup, cat, "2026-11-28", d.drop(columns=["tipo", "tam", "p0", "pack"])))
    return out


def _subcat(ruta, raices):
    """Cada sitio escribe la ruta distinto (Santa Isabel pone 'Botillería' al final):
    se quitan los nombres de categoria raiz y se toma el primer nivel que queda."""
    niveles = [n.strip() for n in str(ruta).split(" / ") if n.strip() and _norm(n) not in raices]
    return niveles[0] if niveles else "Sin subcategoría"


@lru_cache(maxsize=1)
def _cache(firma):
    return cargar()


def _firma():
    """Huella barata de la base: cambia si hay datos nuevos/actualizados o si se reclasifico una categoria."""
    try:
        with engine.connect() as con:
            a = con.execute(select(func.max(Precio.actualizado_en), func.max(Precio.id))).one()
            b = con.execute(select(func.count(CS.id), func.coalesce(func.sum(CS.categoria_canonica_id), 0))).one()
            c = con.execute(select(func.count(CC.id))).scalar()
        return (str(a[0]), a[1], b[0], b[1], c)
    except Exception:
        return ("sin-conexion", int(time.time() // 30))   # reintenta cada 30 s si la base no responde


def datos():
    """Recarga solo si cambio algo en la base (basta refrescar el navegador)."""
    return _cache(_firma())


def categorias(df):
    return sorted(df.cat.unique())


def seleccion(df, cat):
    if cat in set(df.cat):
        return df[df.cat == cat]
    return df.drop_duplicates(["super", "clave"])        # "Todas": sin contar dos veces


def _tok(x):
    return frozenset(w for w in _norm(x).split() if len(w) > 1)


def _pares_nombre(d, usadas, umbral=.6):
    """Productos SIN codigo en comun: misma marca + mismo formato + nombre parecido (>=60% de palabras iguales)."""
    j = d[(d.super == "Jumbo") & ~d.clave.isin(usadas)]
    s = d[(d.super == "Santa Isabel") & ~d.clave.isin(usadas)]
    by = {}
    for i, (m, f, n) in enumerate(zip(s.marca_n, s.formato, s.nombre_corto)):
        if m and f:
            by.setdefault((m, f), []).append((i, _tok(n)))
    cand = []
    for i, (m, f, n) in enumerate(zip(j.marca_n, j.formato, j.nombre_corto)):
        tj = _tok(n)
        for k, ts in by.get((m, f), []):
            u = len(tj & ts) / max(1, len(tj | ts))
            if u >= umbral:
                cand.append((u, i, k))
    uj, us, filas = set(), set(), []
    for u, i, k in sorted(cand, reverse=True):         # los mas parecidos primero, uno a uno
        if i in uj or k in us:
            continue
        uj.add(i)
        us.add(k)
        a, b = j.iloc[i], s.iloc[k]
        if pd.notna(a.precio) and pd.notna(b.precio):
            filas.append({"nombre": a.nombre_corto, "formato": a.formato, "Jumbo": a.precio, "Santa Isabel": b.precio,
                          "dif": (a.precio / b.precio - 1) * 100, "via": "Nombre parecido"})
    return filas


def pares(d, similares=False):
    """Productos en ambas cadenas: mismo codigo (seguro). Con similares=True suma los de nombre parecido (menos seguro)."""
    cols = ["nombre", "formato", *SUPERS, "dif", "via"]
    p = d.pivot_table(index="clave", columns="super", values="precio", aggfunc="first")
    if not set(SUPERS) <= set(p.columns):
        return pd.DataFrame(columns=cols)
    p = p[SUPERS].dropna()
    u = d[d.super == "Jumbo"].drop_duplicates("clave").set_index("clave")
    p["nombre"], p["formato"] = u.nombre_corto.reindex(p.index), u.formato.reindex(p.index)
    p["dif"] = (p["Jumbo"] / p["Santa Isabel"] - 1) * 100     # >0: Jumbo mas caro
    p["via"] = "Mismo código"
    p = p.reset_index(drop=True)[cols]
    if similares:
        extra = _pares_nombre(d, set(d[d.super == "Jumbo"].clave) & set(d[d.super == "Santa Isabel"].clave))
        if extra:
            p = pd.concat([p, pd.DataFrame(extra)[cols]], ignore_index=True)
    return p


def buscar(df, texto, cat):
    """Busca en nombre + categoria + marca, sin tildes ni mayusculas; 'cervezas' encuentra 'cerveza'.
    Todas las palabras deben aparecer (AND)."""
    d = seleccion(df, cat)
    for t in _norm(texto).split():
        t = t[:-1] if len(t) > 3 and t.endswith("s") else t
        d = d[d.busca.str.contains(t, regex=False)]
    return d


def marcas_venn(d):
    m = {s: set(d[d.super == s].marca.dropna().str.lower()) for s in SUPERS}
    return {"Solo Jumbo": len(m["Jumbo"] - m["Santa Isabel"]),
            "En ambas": len(m["Jumbo"] & m["Santa Isabel"]),
            "Solo Santa Isabel": len(m["Santa Isabel"] - m["Jumbo"])}


def peso(v):
    return "–" if pd.isna(v) else "$" + f"{v:,.0f}".replace(",", ".")


def _n(v):
    return "–" if pd.isna(v) else f"{v:,.0f}".replace(",", ".")


def _pct(v):
    return "–" if pd.isna(v) else f"{v:.1f}%".replace(".", ",")


def marcador(d):
    """Filas (metrica, [valor J, valor S], [texto J, texto S], indice_ganador|None)."""
    g = {s: d[d.super == s] for s in SUPERS}
    cal = [
        ("Productos únicos", lambda x: len(x), "max", _n),
        ("Marcas distintas", lambda x: x.marca.str.lower().nunique(), "max", _n),
        ("Productos en oferta", lambda x: int(x.en_oferta.sum()), "max", _n),
        ("% del surtido en oferta", lambda x: x.en_oferta.mean() * 100, "max", _pct),
        ("Descuento mediano", lambda x: x.dto.median(), "max", _pct),
        ("Ahorro mediano por oferta", lambda x: (x.precio_antes - x.precio)[x.en_oferta].median(), "max", peso),
        ("Precio mediano del surtido", lambda x: x.precio.median(), "min", peso),
    ]
    filas = []
    for et, fn, modo, fmt in cal:
        v = [fn(g[s]) if len(g[s]) else np.nan for s in SUPERS]
        gan = None
        if not any(pd.isna(x) for x in v) and v[0] != v[1]:
            gan = int(np.argmax(v) if modo == "max" else np.argmin(v))
        filas.append((et, v, [fmt(x) for x in v], gan))
    p = pares(d)
    if len(p):
        v = [int((p.dif < 0).sum()), int((p.dif > 0).sum())]
        filas.append((f"Más barato en productos compartidos (de {len(p)})", v, [_n(x) for x in v],
                      None if v[0] == v[1] else int(np.argmax(v))))
    return filas


def fechas(df):
    return " · ".join(f"{s}: {df[df.super == s].fecha_arch.max()}" for s in SUPERS if s in set(df.super))


def aviso(df, cat):
    cats = categorias(df) if cat == "Todas" else [cat]
    sub, msgs = df[df.cat.isin(cats)], []
    if df.attrs.get("demo"):
        msgs.append("DATOS DE DEMOSTRACIÓN (inventados): la base de datos está vacía, sin categorías mapeadas o no responde. Mira el README.")
    for c in cats:
        falta = [s for s in SUPERS if s not in set(sub[sub.cat == c].super)]
        if falta:
            msgs.append(f"{titulo(c)}: sin datos de {', '.join(falta)}.")
    if (sub.groupby("cat").fecha_arch.nunique() > 1).any():
        msgs.append("Hay categorías con fechas distintas entre cadenas: los precios no son del mismo día.")
    return " ".join(msgs)
