# Jumbo vs Santa Isabel — scraper + PostgreSQL + dashboard

## Qué cambió
- Los parquet se reemplazan por **PostgreSQL** (SQLAlchemy 2).
- Las categorías se **normalizan** con `config/mapeo_categorias.csv` (cada categoría de cada tienda → una categoría canónica).
- El scraper guarda en la base y el dashboard lee de la base. `app.py` y los gráficos no cambiaron; `carga.py` solo cambia de dónde lee.

## Puesta en marcha
```bash
pip install -r requirements.txt
cp .env.example .env              # y ajusta DATABASE_URL si no usas el docker-compose
docker compose up -d              # PostgreSQL local (opcional)
python -m scripts.init_db         # crea tablas + carga el mapeo del CSV
python -m scripts.migrar_parquet  # (opcional) sube tus parquet antiguos de ./datos o ./dato
python -m scraper.run             # scrapea todo lo registrado
python app.py                     # dashboard en http://127.0.0.1:8050
```

## Uso diario
```bash
python -m scraper.run                                    # todas las categorías registradas
python -m scraper.run --super jumbo --categoria carnes-y-pescados
```

## Agregar una categoría nueva
1. Añade una fila por cada tienda en `config/mapeo_categorias.csv`:
   ```
   supermercado,slug_origen,categoria_canonica,nombre_canonica
   santaisabel,lacteos,lacteos,Lácteos
   jumbo,lacteos-y-huevos,lacteos,Lácteos
   ```
   `slug_origen` es el nombre tal como aparece en la URL del sitio (`/<slug_origen>?page=1`).
2. `python -m scripts.sync_categorias`
3. `python -m scraper.run`

Reclasificar es inmediato y afecta también al histórico (el mapeo se resuelve al consultar, no al guardar).
Si el scraper encuentra una categoría que no está en el CSV, igual guarda los datos pero queda *sin clasificar* y el dashboard la ignora hasta que la mapees (se lista al final de cada corrida).

## Agregar un supermercado
1. Una entrada en `SUPERMERCADOS` de `supdb/config.py` (slug, nombre, base_url).
2. Sus categorías en el CSV de mapeo + `python -m scripts.sync_categorias`.
3. `python -m scraper.run --super <slug>`

El parser (`scraper/parser.py`) es el de Santa Isabel. Jumbo usaba las mismas columnas, pero si su HTML difiere hay que ajustar los selectores (o hacer un parser por cadena).
El dashboard compara dos cadenas: `SUPERS` en `carga.py` y los colores en `app.py` son lo que habría que generalizar para comparar más de dos.

## Esquema
- `supermercado`, `categoria_canonica`, `categoria_super` (mapeo tienda → canónica; `NULL` = sin clasificar)
- `producto`: único por `(supermercado_id, sku)`; nombre, marca, url
- `precio`: una observación por `(producto, categoria_super, fecha)`: precio, precio_antes, cantidad, precio_x_kg, ruta de subcategorías

Reejecutar el mismo día actualiza en vez de duplicar. Cada categoría se guarda en una sola transacción (todo o nada); si la descarga viene vacía no se toca lo anterior.
Para evolucionar el esquema más adelante, lo recomendable es agregar Alembic.
