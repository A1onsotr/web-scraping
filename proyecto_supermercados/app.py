"""Dashboard Jumbo vs Santa Isabel: una categoria y una vista a la vez, sin scroll de pagina.
   python app.py  ->  http://127.0.0.1:8050   (datos en ./datos o DATOS_DIR=ruta)"""
import os
import socket
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import ALL, Dash, Input, Output, State, callback, ctx, dash_table, dcc, html
from dash.exceptions import PreventUpdate

from carga import (SUPERS, aviso, buscar, categorias, datos, fechas, marcador, marcas_venn,
                   pares, peso, seleccion, titulo)

J, S, GRIS = "#13778a", "#b0366f", "#8a98a0"
COLOR = {"Jumbo": J, "Santa Isabel": S}       # mismo color = misma cadena en TODA la app
px.defaults.template = "plotly_white"
px.defaults.color_discrete_map = COLOR
VISTAS = [("resumen", "Resumen"), ("surtido", "Surtido"), ("ofertas", "Ofertas"),
          ("precios", "Precios"), ("marcas", "Marcas"), ("comparador", "Comparador"), ("detalle", "Detalle")]


# ---------- graficos (sin alto fijo: se ajustan a la tarjeta) ----------
def estilo(f):
    f.update_layout(height=None, autosize=True, margin=dict(l=8, r=8, t=28, b=8), legend_title_text="",
                    legend=dict(orientation="h", y=1.1, x=0), font=dict(family="Public Sans, system-ui, sans-serif", size=12))
    return f


def vacio(msg="Sin datos para esta selección"):
    f = go.Figure()
    f.add_annotation(text=msg, showarrow=False, font=dict(size=14, color="#5d6c75"))
    f.update_layout(xaxis_visible=False, yaxis_visible=False)
    return estilo(f)


def top_sub(d, k=10):
    return d.subcat.value_counts().head(k).index


def barras(m, x, y, **kw):
    f = px.bar(m, x=x, y=y, color="super", barmode="group", text_auto=kw.pop("fmt", True), **kw)
    f.update_traces(textposition="outside", cliponaxis=False)
    return estilo(f)


def g_surtido(d):
    m = d[d.subcat.isin(top_sub(d))].groupby(["subcat", "super"]).size().reset_index(name="n")
    f = barras(m, "n", "subcat", orientation="h", labels={"n": "Productos", "subcat": ""}, fmt=",.0f")
    return f.update_yaxes(categoryorder="total ascending")


def g_venn(d):
    v = marcas_venn(d)
    f = px.bar(x=list(v), y=list(v.values()), color=list(v), text=list(v.values()),
               color_discrete_map={"Solo Jumbo": J, "Solo Santa Isabel": S, "En ambas": GRIS}, labels={"x": "", "y": "Marcas"})
    f.update_traces(textposition="outside", cliponaxis=False)
    return estilo(f.update_layout(showlegend=False))


def g_estado(d):
    m = d.groupby("super").en_oferta.mean().mul(100).reset_index()
    f = px.bar(m, x="super", y="en_oferta", color="super", labels={"super": "", "en_oferta": "% de productos en oferta"})
    f.update_traces(texttemplate="%{y:.1f}%", textposition="outside", cliponaxis=False)
    return estilo(f.update_layout(showlegend=False, yaxis_range=[0, max(5, m.en_oferta.max() * 1.25)]))


def g_desc(d):
    o = d[d.en_oferta].copy()
    if o.empty:
        return vacio("Ningún producto con precio tachado")
    tr = ["Hasta 10%", "10–20%", "20–30%", "30–40%", "Más de 40%"]
    o["tramo"] = pd.cut(o.dto, [0, 10, 20, 30, 40, 101], labels=tr)
    m = o.groupby(["super", "tramo"], observed=False).size().reset_index(name="n")
    m["pct"] = m.n / m.groupby("super").n.transform("sum") * 100
    f = barras(m, "tramo", "pct", labels={"tramo": "Descuento", "pct": "% de las ofertas"}, category_orders={"tramo": tr})
    return f.update_traces(texttemplate="%{y:.0f}%")


def g_osub(d):
    m = d[d.subcat.isin(top_sub(d))].groupby(["subcat", "super"]).en_oferta.mean().mul(100).reset_index()
    f = barras(m, "en_oferta", "subcat", orientation="h", labels={"en_oferta": "% en oferta", "subcat": ""})
    return f.update_yaxes(categoryorder="total ascending").update_traces(texttemplate="%{x:.0f}%")


def g_comp(p):
    if p.empty:
        return vacio("Sin productos compartidos entre cadenas")
    n = [int((p.dif < 0).sum()), int((p.dif == 0).sum()), int((p.dif > 0).sum())]
    et = ["Más barato en Jumbo", "Mismo precio", "Más barato en Santa Isabel"]
    f = px.bar(x=et, y=n, color=et, color_discrete_map=dict(zip(et, [J, GRIS, S])), labels={"x": "", "y": "Productos"},
               text=[f"{k} ({k / len(p) * 100:.0f}%)" for k in n])
    f.update_traces(textposition="outside", cliponaxis=False)
    return estilo(f.update_layout(showlegend=False))


def g_dif(p):
    if p.empty:
        return vacio("Sin productos compartidos entre cadenas")
    f = px.histogram(p[p.dif.between(-50, 50)], x="dif", nbins=25, labels={"dif": "Precio de Jumbo respecto a Santa Isabel (%)"})
    f.add_vline(x=0, line_dash="dot", line_color="#1b272e")
    f.add_annotation(x=0, xref="x", xanchor="right", xshift=-6, y=1.08, yref="paper", text="◀ Jumbo más barato", showarrow=False, font_color=J)
    f.add_annotation(x=0, xref="x", xanchor="left", xshift=6, y=1.08, yref="paper", text="Jumbo más caro ▶", showarrow=False, font_color=S)
    f.update_traces(marker_color=GRIS)
    return estilo(f.update_layout(yaxis_title="Productos"))


def g_tramos(d):
    q = d.precio.quantile([.25, .5, .75]).round(-1).tolist()
    ed = [-np.inf, *q, np.inf]
    et = [f"Hasta {peso(q[0])}", f"{peso(q[0])}–{peso(q[1])}", f"{peso(q[1])}–{peso(q[2])}", f"Más de {peso(q[2])}"]
    if len(set(ed)) < 5:
        return vacio("Muy pocos precios distintos para armar rangos")
    t = d.assign(tr=pd.cut(d.precio, ed, labels=et))
    m = t.groupby(["super", "tr"], observed=False).size().reset_index(name="n")
    m["pct"] = m.n / m.groupby("super").n.transform("sum") * 100
    f = barras(m, "tr", "pct", labels={"tr": "Precio del producto", "pct": "% de los productos"}, category_orders={"tr": et})
    return f.update_traces(texttemplate="%{y:.0f}%")


def g_sub(d):
    kg = d.precio_u.notna().mean() > .5          # precio por kg/L calculado desde el contenido del nombre
    col = "precio_u" if kg else "precio"
    m = d[d.subcat.isin(top_sub(d))].groupby(["subcat", "super"])[col].median().reset_index()
    f = barras(m, col, "subcat", orientation="h", fmt=",.0f",
               labels={col: "Precio mediano por kg o litro ($)" if kg else "Precio mediano ($)", "subcat": ""})
    return f.update_yaxes(categoryorder="total ascending")


def g_marc(d, k=6):
    t = d.dropna(subset=["marca"]).groupby(["super", "marca"]).size().rename("n").reset_index()
    if t.empty:
        return vacio()
    t["pct"] = t.n / t.groupby("super").n.transform("sum") * 100
    t = t.sort_values("pct", ascending=False).groupby("super").head(k).sort_values("pct")
    t["corta"] = t.marca.str.slice(0, 20)
    f = px.bar(t, x="pct", y="corta", color="super", facet_col="super", orientation="h", custom_data=["marca"],
               labels={"pct": "% de los productos", "corta": ""}, facet_col_spacing=.2)
    f.update_traces(texttemplate="%{x:.1f}%", textposition="outside", cliponaxis=False, textfont_size=11)
    f.update_yaxes(matches=None, showticklabels=True, automargin=True)
    f.update_xaxes(matches=None, range=[0, t.pct.max() * 1.45], showgrid=False)    # espacio para la etiqueta
    f.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
    return estilo(f.update_layout(showlegend=False))


# ---------- tablas ----------
def tabla(id_, cols, rows, full=None, ancho=None):
    tips = [{"Producto": {"value": x, "type": "text"}} for x in full] if full is not None else None
    return dash_table.DataTable(id=id_, data=rows, columns=[{"name": c, "id": c} for c in cols], page_size=10,
                                style_as_list_view=True, style_header={"fontWeight": "700"}, tooltip_data=tips, tooltip_delay=0,
                                style_cell={"textAlign": "left", "padding": "6px 8px", "fontFamily": "inherit", "fontSize": "13px",
                                            "overflow": "hidden", "textOverflow": "ellipsis", "maxWidth": 220})


def filas_prod(t, extra=()):
    rows = [dict(Cadena=r.super, Producto=r.nombre_corto, Formato=r.formato or "–", Precio=peso(r.precio),
                 **{"Antes": peso(r.precio_antes), "Dto.": "" if pd.isna(r.dto) else f"{r.dto:.0f}%"}) for r in t.itertuples()]
    return rows, list(t.nombre)


COLS_PROD = ["Cadena", "Producto", "Formato", "Precio", "Antes", "Dto."]


def prod_marca(d, marca):
    t = d[d.marca.str.lower() == str(marca).lower()].sort_values(["super", "precio"], ascending=[True, False])
    rows, full = filas_prod(t)
    vis = t.marca.iloc[0] if len(t) else marca
    return rows, [{"Producto": {"value": x, "type": "text"}} for x in full], f"Productos de {vis} ({len(t)})"


def tabla_marcador(filas):
    cab = html.Tr([html.Th("")] + [html.Th(s, style={"color": COLOR[s]}) for s in SUPERS])
    cuerpo = [html.Tr([html.Td(et)] + [html.Td(t[i], className="gana" if gan == i else "") for i in range(2)])
              for et, _, t, gan in filas]
    return html.Table([html.Thead(cab), html.Tbody(cuerpo)], className="marcador")


def kpis(filas):
    pick = {f[0].split(" (")[0]: f for f in filas}
    claves = {"Productos únicos": "Productos únicos", "% del surtido en oferta": "% en oferta", "Descuento mediano": "Descuento mediano",
              "Más barato en productos compartidos": "Más barato (productos compartidos)"}
    cards = []
    for k, nom in claves.items():
        if k in pick:
            _, _, t, gan = pick[k]
            vals = [html.Div([html.Span(s, className="cad", style={"color": COLOR[s]}),
                              html.Span(t[i], className="num" + (" gana" if gan == i else ""))], className="par")
                    for i, s in enumerate(SUPERS)]
            cards.append(html.Div([html.P(nom, className="sub"), *vals], className="kpi"))
    return cards


# ---------- vistas: cada una cabe en una pantalla ----------
def card(gid, tit, nota, fig):
    return html.Div([html.H3(tit), html.P(nota, className="sub"),
                     html.Div(dcc.Graph(id=gid, figure=fig, responsive=True, config={"displayModeBar": False}), className="gwrap")],
                    className="card")


def vista(nombre, d, p, filas, cat):
    if nombre == "resumen":
        gj, gs = (sum(1 for f in filas if f[3] == i) for i in (0, 1))
        return html.Div([html.P(f"En {titulo(cat)}, Jumbo lidera {gj} indicadores y Santa Isabel {gs}.", className="lead"),
                         html.Div(kpis(filas), className="kpis"),
                         html.P("Verde = cadena que lidera. El precio mediano depende del surtido de cada cadena; "
                                "para comparar precios usa la vista Precios.", className="sub"),
                         html.Div(tabla_marcador(filas), className="w")], className="vista v-resumen")
    if nombre == "surtido":
        return html.Div([card("g_surtido", "Productos por subcategoría", "Más largo = más productos (10 subcategorías más grandes).", g_surtido(d)),
                         card("g_venn", "Marcas exclusivas y en común", "Cuántas marcas vende solo una cadena y cuántas ambas.", g_venn(d))],
                        className="vista", style={"gridTemplateColumns": "2fr 1fr"})
    if nombre == "ofertas":
        return html.Div([card("g_estado", "% de productos en oferta", "Oferta = precio tachado mayor al actual.", g_estado(d)),
                         card("g_desc", "Tamaño de los descuentos", "Entre las ofertas de cada cadena, % por tramo de descuento.", g_desc(d)),
                         card("g_osub", "Ofertas por subcategoría", "% de cada subcategoría en oferta.", g_osub(d))],
                        className="vista", style={"gridTemplateColumns": "0.8fr 1.2fr 1.4fr"})
    if nombre == "precios":
        return html.Div([card("g_comp", "Mismo producto: ¿dónde sale más barato?", "Solo productos que venden ambas cadenas.", g_comp(p)),
                         card("g_dif", "¿Cuánto más caro o barato?", "Productos compartidos agrupados por diferencia de precio.", g_dif(p)),
                         card("g_tramos", "Productos por rango de precio", "Los rangos parten la categoría en 4 grupos iguales.", g_tramos(d)),
                         card("g_sub", "Precio típico por subcategoría", "Mediana: la mitad de los productos cuesta menos.", g_sub(d))],
                        className="vista", style={"gridTemplateColumns": "1fr 1fr", "gridTemplateRows": "1fr 1fr"})
    if nombre == "marcas":
        g = (d.dropna(subset=["marca"]).assign(m=lambda x: x.marca.str.lower()).groupby("m")
             .agg(marca=("marca", "first"), n=("marca", "size")).sort_values("n", ascending=False))
        top = g.index[0] if len(g) else ""
        rows, tips, tit = prod_marca(d, top) if top else ([], [], "Sin marcas")
        tb = dash_table.DataTable(id="tabla_marca", data=rows, columns=[{"name": c, "id": c} for c in COLS_PROD], tooltip_data=tips,
                                  tooltip_delay=0, page_size=9, style_as_list_view=True, style_header={"fontWeight": "700"},
                                  style_cell={"textAlign": "left", "padding": "6px 8px", "fontFamily": "inherit", "fontSize": "13px",
                                              "overflow": "hidden", "textOverflow": "ellipsis", "maxWidth": 200})
        dd = dcc.Dropdown(id="dd_marca", options=[{"label": f"{r.marca} ({r.n})", "value": r.Index} for r in g.itertuples()],
                          value=top, clearable=False, placeholder="Elige o escribe una marca…")
        return html.Div([card("g_marc", "Las 6 marcas más presentes en cada cadena", "% de los productos de la cadena. Haz clic en una barra para verla.", g_marc(d)),
                         html.Div([html.H3(tit, id="marca_tit"), html.P("Elige cualquier marca de la categoría (entre paréntesis, cuántos productos). Orden: mayor a menor precio.", className="sub"),
                                   dd, tb], className="card libre")], className="vista", style={"gridTemplateColumns": "1.1fr 1fr"})
    if nombre == "comparador":
        cp = [{"name": c, "id": c} for c in ["Producto", "Formato", "Jumbo", "Santa Isabel", "Diferencia", "Coincidencia"]]
        ct = [{"name": c, "id": c} for c in ["Cadena", "Producto", "Formato", "Precio", "Por kg o L"]]
        estilo_t = {"textAlign": "left", "padding": "6px 8px", "fontFamily": "inherit", "fontSize": "13px",
                    "overflow": "hidden", "textOverflow": "ellipsis", "maxWidth": 200}
        t1 = dash_table.DataTable(id="tabla_par", data=[], columns=cp, page_size=8, style_as_list_view=True, tooltip_delay=0,
                                  style_header={"fontWeight": "700"}, style_cell=estilo_t)
        t2 = dash_table.DataTable(id="tabla_todos", data=[], columns=ct, page_size=8, style_as_list_view=True, tooltip_delay=0,
                                  style_header={"fontWeight": "700"}, style_cell=estilo_t)
        return html.Div([
            html.Div([dcc.Input(id="q", type="text", debounce=True, placeholder="Busca un producto: cerveza, whisky, pollo…", className="busca"),
                      dcc.Checklist(id="todas", options=[{"label": " Buscar en todas las categorías", "value": "t"}], value=[], className="chk"),
                      html.Span("Escribe y presiona Enter.", id="comp_res", className="sub")], className="barra"),
            html.Div([html.Div([html.H3("Mismo producto en ambas cadenas"),
                                html.P("Coincidencia «Mismo código» es segura; «Nombre parecido» (misma marca, formato y 60% de las palabras) conviene revisarla.", className="sub"), t1], className="card"),
                      html.Div([html.H3("Todos los resultados"),
                                html.P("Ordenados por precio por kg o litro, de más barato a más caro (contenido leído del nombre).", className="sub"), t2], className="card")],
                     className="grid2")], className="vista", style={"gridTemplateRows": "auto 1fr"})
    t = d[d.en_oferta].nlargest(10, "dto")
    r1, f1 = filas_prod(t)
    q = p.reindex(p.dif.abs().sort_values(ascending=False).index).head(10).rename(columns={"Santa Isabel": "SI"}) if len(p) else p
    r2 = [dict(Producto=r.nombre, Formato=r.formato or "–", Jumbo=peso(r.Jumbo), **{"Santa Isabel": peso(r.SI)},
               Diferencia=f"{r.dif:+.0f}%", **{"Más barato en": "Jumbo" if r.dif < 0 else "Santa Isabel"}) for r in q.itertuples()] if len(p) else []
    return html.Div([html.Div([html.H3("Los 10 mayores descuentos"), html.P("Pasa el mouse por el producto para ver el nombre completo.", className="sub"),
                               tabla("tabla", COLS_PROD, r1, f1)], className="card"),
                     html.Div([html.H3("Las 10 mayores diferencias de precio"), html.P("Productos que venden ambas cadenas. Diferencia = Jumbo vs Santa Isabel.", className="sub"),
                               tabla("tabla2", ["Producto", "Formato", "Jumbo", "Santa Isabel", "Diferencia", "Más barato en"], r2,
                                     list(q.nombre) if len(p) else [])], className="card")],
                    className="vista", style={"gridTemplateColumns": "1fr 1fr"})


# ---------- app ----------
def layout():
    df = datos()
    cats = categorias(df)
    return html.Div([
        dcc.Store(id="estado", data={"cat": cats[0], "vista": "resumen"}),
        html.Header([
            html.Div([html.Strong("Jumbo vs Santa Isabel"), html.Span(fechas(df), className="sub"),
                      html.Div([html.Button(titulo(c), id={"type": "cat", "index": c}, n_clicks=0) for c in cats], className="botones")],
                     className="top"),
            html.Nav([html.Button(t, id={"type": "vista", "index": i}, n_clicks=0) for i, t in VISTAS]),
        ]),
        html.P(id="aviso", className="aviso"),
        html.Main(id="contenido"),
    ], id="app")


app = Dash(__name__, title="Jumbo vs Santa Isabel", suppress_callback_exceptions=True,
           assets_folder=str(Path(__file__).parent / "assets"))
app.layout = layout


@callback(Output("estado", "data"), Input({"type": "cat", "index": ALL}, "n_clicks"),
          Input({"type": "vista", "index": ALL}, "n_clicks"), State("estado", "data"), prevent_initial_call=True)
def elegir(_c, _v, est):
    t = ctx.triggered_id
    if not t:
        raise PreventUpdate
    return {**est, "cat" if t["type"] == "cat" else "vista": t["index"]}


@callback(Output({"type": "cat", "index": ALL}, "className"), Output({"type": "vista", "index": ALL}, "className"),
          Output("aviso", "children"), Output("contenido", "children"), Input("estado", "data"))
def dibujar(est):
    df = datos()
    cats = categorias(df)
    cat = est["cat"] if est["cat"] in cats else cats[0]
    d = seleccion(df, cat)
    p = pares(d)
    ids_c = [o["id"]["index"] for o in ctx.outputs_list[0]]
    ids_v = [o["id"]["index"] for o in ctx.outputs_list[1]]
    return ([("on" if i == cat else "") for i in ids_c], [("on" if i == est["vista"] else "") for i in ids_v],
            aviso(df, cat), vista(est["vista"], d, p, marcador(d), cat))


@callback(Output("dd_marca", "value"), Output("tabla_marca", "data"), Output("tabla_marca", "tooltip_data"), Output("marca_tit", "children"),
          Input("dd_marca", "value"), Input("g_marc", "clickData"), State("estado", "data"), prevent_initial_call=True)
def cambiar_marca(v, cd, est):
    marca = str(cd["points"][0]["customdata"][0]).lower() if ctx.triggered_id == "g_marc" and cd else v
    if not marca:
        raise PreventUpdate
    return (marca, *prod_marca(seleccion(datos(), est["cat"]), marca))


@callback(Output("tabla_par", "data"), Output("tabla_par", "tooltip_data"), Output("tabla_todos", "data"),
          Output("tabla_todos", "tooltip_data"), Output("comp_res", "children"),
          Input("q", "value"), Input("todas", "value"), State("estado", "data"))
def comparar(q, todas, est):
    if not q or not q.strip():
        return [], [], [], [], "Escribe un producto (cerveza, whisky, pollo…) y presiona Enter."
    cat = "Todas" if todas else est["cat"]
    r = buscar(datos(), q, cat)
    if r.empty:
        return [], [], [], [], f"Sin resultados para «{q}» en {'todas las categorías' if todas else titulo(cat)}."
    p = pares(r, similares=True)
    n = {s: int((r.super == s).sum()) for s in SUPERS}
    med = r.groupby("super").precio_u.median()
    txt = f"{n['Jumbo']} en Jumbo · {n['Santa Isabel']} en Santa Isabel · {len(p)} comparables"
    if len(p):
        txt += f" · Jumbo más barato en {int((p.dif < 0).sum())} y Santa Isabel en {int((p.dif > 0).sum())}"
    if med.notna().all():
        txt += f" · mediana por kg o L: Jumbo {peso(med['Jumbo'])}, Santa Isabel {peso(med['Santa Isabel'])}"
    p = p.reindex(p.dif.abs().sort_values(ascending=False).index)
    r1 = [dict(Producto=x.nombre, Formato=x.formato or "–", Jumbo=peso(x.Jumbo), **{"Santa Isabel": peso(x.SI)},
               Diferencia=f"{x.dif:+.0f}%", Coincidencia=x.via) for x in p.rename(columns={"Santa Isabel": "SI"}).itertuples()]
    q2 = r.sort_values("precio_u", na_position="last")
    r2 = [dict(Cadena=x.super, Producto=x.nombre_corto, Formato=x.formato or "–", Precio=peso(x.precio),
               **{"Por kg o L": "–" if pd.isna(x.precio_u) else f"{peso(x.precio_u)}/{x.um}"}) for x in q2.itertuples()]
    tip = lambda nombres: [{"Producto": {"value": v, "type": "text"}} for v in nombres]
    names = dict(zip(r.nombre_corto, r.nombre))
    return r1, tip(p.nombre.map(names).fillna(p.nombre)), r2, tip(q2.nombre), txt


def puerto_libre(inicio):
    for p in range(inicio, inicio + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise SystemExit("No encontre un puerto libre")


if __name__ == "__main__":
    p = puerto_libre(int(os.environ.get("PORT", 8050)))
    print(f"\n>>> Abre http://127.0.0.1:{p}\n")
    app.run(debug=False, host="127.0.0.1", port=p)
