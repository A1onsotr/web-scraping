"""Descarga paginada de una categoría (misma lógica de reintentos y pausas del scraper original)."""
import random
import time

from bs4 import BeautifulSoup
from curl_cffi import requests

from .parser import extraer_producto


def extraccion_pagina(BASE_URL, categoria):
    sesion = requests.Session()          # fuera del while: se crea UNA vez
    filas_total = []
    pagina = 1

    while True:
        url = f"{BASE_URL}/{categoria}?page={pagina}"

        # --- Reintentos con espera creciente ---
        resp = None
        for intento in range(3):
            try:
                resp = sesion.get(url, impersonate="chrome", timeout=15)
            except Exception as e:
                print(f"Página {pagina}, intento {intento + 1}: {e}")
                resp = None
            if resp is not None and resp.status_code == 200:
                break
            time.sleep(7 * (intento + 1))

        if resp is None or resp.status_code != 200:
            print(f"Página {pagina}: no se pudo descargar, termino.")
            break

        soup = BeautifulSoup(resp.text, "html.parser")

        filas = extraer_producto(soup)
        if not filas:
            break

        filas_total += filas
        print(f"Página {pagina}: {len(filas)} productos | acumulado: {len(filas_total)}")

        pagina += 1

        # --- Pausa variable entre páginas ---
        time.sleep(random.uniform(7, 20))

    return filas_total
