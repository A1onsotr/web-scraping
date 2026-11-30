"""Carga a la base los parquet antiguos.
   python -m scripts.migrar_parquet [carpeta]       (por defecto ./datos o ./dato)
Acepta datos/<super>/<fecha>/<categoria>.parquet  o  datos/<fecha>/<super>/<categoria>.parquet"""
import re
import sys
from pathlib import Path

import pandas as pd

from supdb.categorias import pendientes, sincronizar
from supdb.config import ALIAS_SUPER, SUPERMERCADOS
from supdb.db import engine
from supdb.models import Base
from supdb.repositorio import guardar

FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def main():
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else next((Path(n) for n in ("datos", "dato") if Path(n).is_dir()), None)
    if base is None or not base.is_dir():
        raise SystemExit("No encontré la carpeta de parquet. Pásala como argumento.")
    Base.metadata.create_all(engine)
    sincronizar()

    n_arch = 0
    for f in sorted(base.glob("*/*/*.parquet")):
        a, b = f.parent.parent.name, f.parent.name
        fecha, sup = (a, b) if FECHA.match(a) else (b, a)
        sup = ALIAS_SUPER.get(sup.lower(), sup.lower())
        if not FECHA.match(fecha) or sup not in SUPERMERCADOS:
            print(f"[salto] {f} (no reconozco cadena/fecha)")
            continue
        df = pd.read_parquet(f)
        guardar(df.to_dict("records"), sup, f.stem, fecha)
        n_arch += 1
    print(f"\n{n_arch} archivos migrados.")
    if pendientes():
        print("Sin clasificar:", pendientes())


if __name__ == "__main__":
    main()
