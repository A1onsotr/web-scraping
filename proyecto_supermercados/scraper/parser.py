"""Extracción de productos desde el HTML de una página de categoría (sin cambios respecto al scraper original)."""
import json
import re
from datetime import datetime


def limpiar_precio(txt):
    """'$3.990' -> 3990"""
    if not txt:
        return None
    digitos = re.sub(r"[^\d]", "", txt)
    return int(digitos) if digitos else None


def extraer_producto(soup):
    '''
    soup : html de la categoría de la i-esima pagina.
    '''
    fecha = datetime.now()
    filas = []
    # Cada tarjeta: el div padre que contiene .plp_card
    for tarjeta in soup.select("div.pb-2.w-full"):
        if tarjeta.select_one("div.plp_card") is None:
            continue

        # --- Nombre y marca (h3 y p dentro del <a>) ---
        tag_nombre = tarjeta.select_one("h3")
        nombre = tag_nombre.get_text(" ", strip=True) if tag_nombre else None

        tag_marca = tarjeta.select_one("a p")
        marca = tag_marca.get_text(" ", strip=True) if tag_marca else None

        # --- Datos extra del JSON del <a> (opcional) ---
        categoria = sku = url = None
        tag_a = tarjeta.select_one("a[data-gtm-product-click]")
        if tag_a:
            url = tag_a.get("href")
            try:
                datos = json.loads(tag_a["data-gtm-product-click"])
                categoria = datos.get("category")
                sku = datos.get("refId")
            except json.JSONDecodeError:
                pass

        # --- Bloque de precio ---
        precio_actual = precio_antes = cantidad = precio_kg = None

        cp = tarjeta.select_one("div.items-baseline.font-bold")
        if cp:
            textos_directos = cp.find_all(string=True, recursive=False)
            precio_actual = limpiar_precio(" ".join(textos_directos))

            tag_tachado = cp.select_one("span.line-through")
            if tag_tachado:
                precio_antes = limpiar_precio(tag_tachado.get_text())

            for sp in cp.select("span.text-grey-dark"):
                if "line-through" not in sp.get("class", []):
                    cantidad = sp.get_text(" ", strip=True).replace("x", "", 1).strip()

        tag_kg = tarjeta.select_one("div.ppum-price-container span")
        if tag_kg:
            precio_kg = limpiar_precio(tag_kg.get_text())

        filas.append({
            "nombre": nombre,
            "marca": marca,
            "precio": precio_actual,
            "precio_antes": precio_antes,
            "cantidad": cantidad,
            "precio_x_kg": precio_kg,
            "categoria": categoria,
            "sku": sku,
            "url": url,
            "fecha": fecha.strftime("%Y-%m-%d"),
        })

    return filas
