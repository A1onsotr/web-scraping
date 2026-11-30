"""Configuración central: conexión a la base y supermercados conocidos."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

try:                                   # .env es opcional
    from dotenv import load_dotenv
    load_dotenv(RAIZ / ".env")
except ImportError:
    pass

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://supermercados:supermercados@localhost:5432/supermercados",
)

# slug -> datos del supermercado. Para agregar uno nuevo: una entrada aquí y filas en el CSV de mapeo.
SUPERMERCADOS = {
    "santaisabel": {"nombre": "Santa Isabel", "base_url": "https://www.santaisabel.cl"},
    "jumbo": {"nombre": "Jumbo", "base_url": "https://www.jumbo.cl"},
}
# nombres de carpeta antiguos (parquet) -> slug
ALIAS_SUPER = {"santa": "santaisabel", "santa-isabel": "santaisabel"}

RUTA_MAPEO = RAIZ / "config" / "mapeo_categorias.csv"
