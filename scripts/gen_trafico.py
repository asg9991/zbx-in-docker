#!/usr/bin/env python3
"""Genera el dashboard "Trafico de Red" desde el inventario de enlaces.

Entrada: docker/observability/trafico/<slug>.yml (equipos e interfaces).
Salida:  el set del sitio (--salida; por defecto dashboards-site/): un JSON por
         dashboard generado.

Un panel por enlace (in/out con umbrales sobre la capacidad contratada), una
fila por seccion del inventario y resumenes de PON y WiFi. Ningun panel filtra
`/.*/`: cada uno consulta un host y un item exactos, asi el dashboard no mezcla
equipos. El mismo inventario define los ítems de tráfico.

Uso: python3 scripts/gen_trafico.py [--inventario <dir>] [--salida <dir>] [--check]
"""

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
INVENTARIO_DEFAULT = ROOT / "docker/observability/trafico"
SALIDA_DEFAULT = ROOT / "docker/observability/grafana/dashboards-site"

SECCIONES = [
    ("proveedores", "Proveedores"),
    ("nucleo", "Nodos y enlaces"),
    ("vlan", "VLAN por nodo"),
    ("acceso", "Acceso"),
    ("servicios", "Servidores y voz"),
    ("pon", "PON / OLT"),
    ("wifi", "WiFi"),
]

DS_ZBX = {"type": "alexanderzobnin-zabbix-datasource", "uid": "zabbix"}

# Item display names by inventory language (default es: client sites stay as
# before; lab inventory opts into en). Keys/expressions in Zabbix are language
# neutral; only the display names follow the inventory.
ITEM_NAMES = {
    "es": {
        "traffic_in": "Trafico entrada {ifname} (Mbps)",
        "traffic_out": "Trafico salida {ifname} (Mbps)",
        "utilization": "Utilizacion {ifname} (%)",
        "wifi_clients": "Clientes WiFi {band}",
        "wifi_radio": "Trafico radio {band} (Mbps)",
        "pon_onus": "ONUs online PON {ifname}",
    },
    "en": {
        "traffic_in": "Inbound traffic {ifname} (Mbps)",
        "traffic_out": "Outbound traffic {ifname} (Mbps)",
        "utilization": "Utilization {ifname} (%)",
        "wifi_clients": "WiFi clients {band}",
        "wifi_radio": "Radio traffic {band} (Mbps)",
        "pon_onus": "ONUs online PON {ifname}",
    },
}


def _item_names(inv: dict) -> dict:
    lang = inv.get("item_lang", "es")
    if lang not in ITEM_NAMES:
        raise SystemExit(f"ERROR: item_lang desconocido en inventario: {lang!r}")
    return ITEM_NAMES[lang]

# Un color estable por tipo de equipo: el ojo separa firewall de switch de OLT
# sin leer la leyenda. Paleta de contraste alto (base Okabe-Ito).
COLOR_KIND = {
    "firewall": "#D55E00",   # vermellon
    "router":   "#8E44AD",   # violeta
    "switch":   "#0072B2",   # azul
    "olt":      "#009E73",   # verde azulado
    "ap":       "#56B4E9",   # celeste
    "onu":      "#E69F00",   # naranja
    "server":   "#7F8C8D",   # gris
    "pbx":      "#B8860B",   # ambar
    "ups":      "#A0522D",   # marron
}
NAV = [
    {"type": "dashboards", "title": "Estado General", "tags": ["nav", "cliente"],
     "asDropdown": True, "icon": "user", "includeVars": False,
     "keepTime": True, "targetBlank": False},
    {"type": "dashboards", "title": "Técnico", "tags": ["nav", "tecnico"],
     "asDropdown": True, "icon": "wrench", "includeVars": False,
     "keepTime": True, "targetBlank": False},
    {"type": "dashboards", "title": "Mapas", "tags": ["nav", "mapa"],
     "asDropdown": True, "icon": "sitemap", "includeVars": False,
     "keepTime": True, "targetBlank": False},
]


def esc(texto: str) -> str:
    """Escapa un literal para que entre en un regex de JS."""
    return re.sub(r"([.*+?^${}()|[\]\\/])", r"\\\1", texto)


def _rel(path: Path) -> str:
    """Ruta legible aunque `--salida` apunte fuera del repo."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _item(itf: dict, clave: str, default: str) -> str:
    """Nombre exacto del item en Zabbix, o el default por convención."""
    return itf.get(clave) or default


def _cap(itf: dict, unidad: str) -> float:
    """Capacidad en la unidad del panel (Mbps por defecto; bps si se pide)."""
    cap = float(itf.get("capacity") or 0)
    return cap * 1_000_000 if unidad == "bps" else cap


def target(host: str, item_regex: str, grupo: str, refid: str = "A",
           alias: str | None = None) -> dict:
    """Target del datasource Zabbix con host e item exactos.

    `alias` agrega la funcion setAlias del plugin para que la serie se llame
    host + interfaz; sin eso, varias series comparten el nombre del item.
    """
    consulta = {
        "refId": refid,
        "datasource": DS_ZBX,
        "queryType": "0",
        "schema": 13,
        "mode": 0,
        "resultFormat": "time_series",
        "group": {"filter": grupo},
        "host": {"filter": f"/^{host}$/"},
        "application": {"filter": ""},
        "item": {"filter": item_regex},
        "itemTag": {"filter": ""},
        "macro": {"filter": ""},
        "proxy": {"filter": ""},
        "trigger": {"filter": ""},
        "tags": {"filter": ""},
        "textFilter": "",
        "itemids": "",
        "useCaptureGroups": False,
        "functions": [],
        "evaltype": "0",
        "countTriggersBy": "",
        "options": {
            "showDisabledItems": False,
            "skipEmptyValues": False,
            "disableDataAlignment": False,
            "useZabbixValueMapping": False,
            "useTrends": "default",
            "count": False,
        },
    }
    if alias:
        consulta["functions"] = [_alias(alias)]
    return consulta


def umbrales(capacity: float) -> dict:
    steps = [{"color": "green", "value": None}]
    if capacity:
        steps.append({"color": "orange", "value": round(capacity * 0.8, 2)})
        steps.append({"color": "red", "value": round(capacity * 0.95, 2)})
    return {"mode": "absolute", "steps": steps}


def panel_enlace(dev: dict, itf: dict, grupo: str, pid: int,
                 grid: dict, unidad: str = "Mbps",
                 simulated: bool = True, names: dict | None = None) -> dict:
    names = names or ITEM_NAMES["es"]
    nombre = f'{dev["label"]} - {itf["ifname"]}'
    capacidad = _cap(itf, unidad)
    detalle = []
    if itf.get("provider"):
        detalle.append(f'proveedor {itf["provider"]}')
    if itf.get("capacity"):
        detalle.append(f'capacidad {itf["capacity"]:g} Mbps')
    if itf.get("role"):
        detalle.append(f'rol {itf["role"]}')
    item_in = _item(itf, "item_in",
                    names["traffic_in"].format(ifname=itf["ifname"]))
    item_out = _item(itf, "item_out",
                     names["traffic_out"].format(ifname=itf["ifname"]))
    descripcion = ("Enlace simulado. " if simulated else "Enlace. ") \
        + " · ".join(detalle).capitalize() + "."
    return {
        "id": pid,
        "type": "timeseries",
        "title": nombre,
        "description": descripcion,
        "datasource": DS_ZBX,
        "gridPos": grid,
        "targets": [
            target(dev["host"], f"/^{esc(item_in)}$/", grupo, "A"),
            target(dev["host"], f"/^{esc(item_out)}$/", grupo, "B"),
        ],
        "fieldConfig": {
            "defaults": {
                "unit": unidad,
                "color": {"mode": "palette-classic"},
                "custom": {
                    "axisCenteredZero": False, "axisColorMode": "text",
                    "axisPlacement": "auto", "barAlignment": 0,
                    "drawStyle": "line", "fillOpacity": 12, "gradientMode": "none",
                    "hideFrom": {"legend": False, "tooltip": False, "viz": False},
                    "lineInterpolation": "linear", "lineWidth": 1, "pointSize": 4,
                    "scaleDistribution": {"type": "linear"},
                    "showPoints": "never", "spanNulls": False,
                    "stacking": {"group": "A", "mode": "none"},
                    "thresholdsStyle": {"mode": "dashed"},
                },
                "mappings": [],
                "thresholds": umbrales(capacidad),
            },
            "overrides": [],
        },
        "options": {
            "legend": {"calcs": ["lastNotNull"], "displayMode": "list",
                       "placement": "bottom", "showLegend": True,
                       "sortBy": "Last *", "sortDesc": True},
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
    }


def panel_barras(titulo: str, descripcion: str, targets: list, unidad: str,
                 pid: int, grid: dict, capacity: float = 0,
                 links: list | None = None,
                 overrides: list | None = None,
                 name_placement: str = "top",
                 color_mode: str = "thresholds") -> dict:
    panel = {
        "id": pid,
        "type": "bargauge",
        "title": titulo,
        "description": descripcion,
        "datasource": DS_ZBX,
        "gridPos": grid,
        "targets": targets,
        "fieldConfig": {
            "defaults": {
                "unit": unidad,
                "min": 0,
                "color": {"mode": color_mode},
                "thresholds": umbrales(capacity),
                "mappings": [],
            },
            "overrides": overrides or [],
        },
        "options": {
            "displayMode": "gradient",
            "valueMode": "color",
            "orientation": "horizontal",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "showUnfilled": True,
            "namePlacement": name_placement,
            "sizing": "auto",
            "minVizWidth": 8,
            "minVizHeight": 16,
            "legend": {"showLegend": False, "displayMode": "list",
                       "placement": "bottom"},
        },
    }
    if links:
        panel["links"] = links
    return panel


def _nombre(dev: dict, itf: dict) -> str:
    """Nombre legible de una serie: host + interfaz."""
    return f'{dev.get("label", dev["host"])} {itf["ifname"]}'


def _alias(nombre: str) -> dict:
    """Funcion setAlias del plugin (nombra la serie en el frontend)."""
    return {
        "text": f"setAlias({nombre})",
        "params": [nombre],
        "def": {"name": "setAlias", "category": "Alias",
                "params": [{"name": "alias", "type": "string"}],
                "defaultParams": []},
        "added": True,
    }


def _colores(nombres: list, kinds: list) -> list:
    """Color estable por tipo de equipo, matcheando el nombre de la serie."""
    return [
        {"matcher": {"id": "byName", "options": nombre},
         "properties": [{"id": "color", "value": {
             "mode": "fixed",
             "fixedColor": COLOR_KIND.get(kind, "#8d8d8d")}}]}
        for nombre, kind in zip(nombres, kinds)
    ]


def panel_stat_grid(titulo, descripcion, targets, nombres, kinds, pid, grid,
                    unidad="Mbps", links=None):
    """Baldosas con nombre y valor; color por tipo de equipo."""
    panel = {
        "id": pid, "type": "stat", "title": titulo, "description": descripcion,
        "datasource": DS_ZBX, "gridPos": grid, "targets": targets,
        "fieldConfig": {"defaults": {
            "unit": unidad, "color": {"mode": "palette-classic"},
            "mappings": [], "noValue": "Sin datos",
            "thresholds": {"mode": "absolute", "steps": [
                {"color": "green", "value": None}]}},
            "overrides": _colores(nombres, kinds)},
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "",
                              "values": False},
            "colorMode": "value", "graphMode": "none",
            "justifyMode": "center", "orientation": "auto",
            "textMode": "value_and_name", "wideLayout": True},
    }
    if links:
        panel["links"] = links
    return panel


def panel_gauge(titulo, descripcion, targets, pid, grid, links=None):
    """Agujas radiales: valor contra 0..100 con umbrales."""
    panel = {
        "id": pid, "type": "gauge", "title": titulo, "description": descripcion,
        "datasource": DS_ZBX, "gridPos": grid, "targets": targets,
        "fieldConfig": {"defaults": {
            "unit": "percent", "min": 0, "max": 100,
            "color": {"mode": "thresholds"}, "thresholds": umbrales(100),
            "mappings": [], "noValue": "Sin datos"},
            "overrides": []},
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "",
                              "values": False},
            "showThresholdLabels": False, "showThresholdMarkers": True,
            "sizing": "auto", "minVizWidth": 75, "minVizHeight": 75,
            "segmentCount": 1, "orientation": "auto",
            "textMode": "value_and_name"},
    }
    if links:
        panel["links"] = links
    return panel


def panel_timeseries(titulo, descripcion, targets, nombres, kinds, pid, grid,
                     unidad="Mbps", links=None):
    """Lineas por enlace, color por tipo de equipo."""
    panel = {
        "id": pid, "type": "timeseries", "title": titulo,
        "description": descripcion, "datasource": DS_ZBX, "gridPos": grid,
        "targets": targets,
        "fieldConfig": {"defaults": {
            "unit": unidad, "color": {"mode": "palette-classic"},
            "custom": {
                "axisCenteredZero": False, "axisColorMode": "text",
                "axisPlacement": "auto", "barAlignment": 0,
                "drawStyle": "line", "fillOpacity": 10, "gradientMode": "none",
                "hideFrom": {"legend": False, "tooltip": False, "viz": False},
                "lineInterpolation": "smooth", "lineWidth": 2, "pointSize": 4,
                "scaleDistribution": {"type": "linear"}, "showPoints": "never",
                "spanNulls": True, "stacking": {"group": "A", "mode": "none"},
                "thresholdsStyle": {"mode": "off"}},
            "mappings": [], "thresholds": {"mode": "absolute", "steps": [
                {"color": "green", "value": None}]}},
            "overrides": _colores(nombres, kinds)},
        "options": {
            "legend": {"calcs": ["lastNotNull"], "displayMode": "list",
                       "placement": "bottom", "showLegend": True,
                       "sortBy": "Last *", "sortDesc": True},
            "tooltip": {"mode": "multi", "sort": "desc"}},
    }
    if links:
        panel["links"] = links
    return panel


def panel_stat_spark(titulo, descripcion, targets, nombres, pid, grid,
                     links=None, unidad="short", decimals=0):
    """Stat con sparkline: valor actual y tendencia chiquita."""
    overrides = _colores(nombres, ["ap"] * len(nombres))
    panel = {
        "id": pid, "type": "stat", "title": titulo, "description": descripcion,
        "datasource": DS_ZBX, "gridPos": grid, "targets": targets,
        "fieldConfig": {"defaults": {
            "unit": unidad, "decimals": decimals,
            "color": {"mode": "palette-classic"},
            "mappings": [], "noValue": "Sin datos",
            "thresholds": {"mode": "absolute", "steps": [
                {"color": "green", "value": None}]}},
            "overrides": overrides},
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "",
                              "values": False},
            "colorMode": "value", "graphMode": "area",
            "justifyMode": "auto", "orientation": "auto",
            "textMode": "value_and_name", "wideLayout": True},
    }
    if links:
        panel["links"] = links
    return panel


def fila(titulo: str, pid: int, y: int) -> dict:
    return {"id": pid, "type": "row", "title": titulo, "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": []}


def _enlaces(inv: dict, seccion: str) -> list:
    return [(d, i) for d in inv["devices"] for i in d.get("interfaces", [])
            if i.get("section") == seccion and i.get("role") not in ("wifi", "pon")]


def _pons(inv: dict) -> list:
    return [(d, i) for d in inv["devices"] for i in d.get("interfaces", [])
            if i.get("role") == "pon"]


def _radios(inv: dict) -> list:
    return [(d, i) for d in inv["devices"] for i in d.get("interfaces", [])
            if i.get("role") == "wifi"]


def _dashboard(titulo: str, uid: str, tags: list, paneles: list) -> dict:
    return {
        "annotations": {"list": []}, "editable": False,
        "fiscalYearStartMonth": 0, "graphTooltip": 1, "id": None,
        "links": NAV, "panels": paneles, "refresh": "1m",
        "schemaVersion": 39, "tags": tags, "templating": {"list": []},
        "time": {"from": "now-6h", "to": "now"},
        "timepicker": {"hidden": False}, "timezone": "browser",
        "title": titulo, "uid": uid, "version": 1, "weekStart": "",
    }


def _targets_mbps(inv, seccion, grupo, solo_kind=None, alias_ifname=False):
    """Targets de trafico de entrada (Mbps) con alias host+interfaz.

    alias_ifname: la tarjeta ya dice el equipo, asi el alias es solo la
    interfaz (Gi1/0/1) y no se corta en la columna de nombres.
    """
    enlaces = _enlaces(inv, seccion)
    if solo_kind:
        enlaces = [(d, i) for d, i in enlaces if d.get("kind") == solo_kind]
    targets, nombres, kinds = [], [], []
    for n, (d, i) in enumerate(enlaces):
        nombre = i["ifname"] if alias_ifname else _nombre(d, i)
        names = _item_names(inv)
        item_in = _item(i, "item_in",
                        names["traffic_in"].format(ifname=i["ifname"]))
        targets.append(target(
            d["host"], f"/^{esc(item_in)}$/", grupo, f"U{n}", alias=nombre))
        nombres.append(nombre)
        kinds.append(d.get("kind"))
    return targets, nombres, kinds


def _targets_util(inv, seccion, grupo):
    """Targets de utilizacion (%) con alias host+interfaz."""
    targets, nombres, kinds = [], [], []
    for n, (d, i) in enumerate(_enlaces(inv, seccion)):
        nombre = _nombre(d, i)
        names = _item_names(inv)
        item_util = _item(i, "item_util",
                          names["utilization"].format(ifname=i["ifname"]))
        targets.append(target(
            d["host"], f"/^{esc(item_util)}$/", grupo, f"U{n}", alias=nombre))
        nombres.append(nombre)
        kinds.append(d.get("kind"))
    return targets, nombres, kinds


def _card(inv, seccion, titulo, grupo, pid, grid):
    """Tarjeta resumen de una seccion, con link a su dashboard de detalle.

    Unidades y panel se eligen por dominio: % donde manda la capacidad
    contratada, Mbps para comparar enlaces, clientes para WiFi.
    """
    detalle = {"title": f"Ver detalle de {titulo.lower()}",
               "url": f"/d/trafico-{seccion}"}
    unidad = inv.get("unit", "Mbps")
    if seccion == "proveedores":
        t, n, k = _targets_util(inv, seccion, grupo)
        if not t:
            return None
        return panel_barras(
            f"{titulo} (%)",
            "Uso de cada enlace WAN sobre la capacidad contratada.",
            t, "percent", pid, grid, capacity=100, links=[detalle])
    if seccion == "nucleo":
        t, n, k = _targets_mbps(inv, seccion, grupo)
        if not t:
            return None
        return panel_stat_grid(
            f"{titulo} ({unidad})",
            "Trafico de entrada de cada enlace de nodos y borde.",
            t, n, k, pid, grid, unidad=unidad, links=[detalle])
    if seccion == "vlan":
        t, n, k = _targets_mbps(inv, seccion, grupo)
        if not t:
            return None
        return panel_timeseries(
            f"{titulo} ({unidad})",
            "Trafico de entrada por VLAN y nodo en el rango de tiempo seleccionado.",
            t, n, k, pid, grid, unidad=unidad, links=[detalle])
    if seccion == "acceso":
        t, n, k = _targets_mbps(inv, seccion, grupo, solo_kind="switch",
                                alias_ifname=True)
        if not t:
            return None
        return panel_barras(
            f"Switch Acceso ({unidad})",
            "Trafico de entrada de cada puerto del switch de acceso.",
            t, unidad, pid, grid, links=[detalle],
            overrides=_colores(n, k), name_placement="left",
            color_mode="palette-classic")
    if seccion == "servicios":
        t, n, k = _targets_mbps(inv, seccion, grupo)
        if not t:
            return None
        return panel_timeseries(
            f"{titulo} ({unidad})",
            "Trafico de entrada de servidores y voz en el rango de tiempo seleccionado.",
            t, n, k, pid, grid, unidad=unidad, links=[detalle])
    if seccion == "pon":
        pons = _pons(inv)
        if not pons:
            return None
        names = _item_names(inv)
        t = []
        for n, (d, i) in enumerate(pons):
            item_util = names["utilization"].format(ifname=i["ifname"])
            t.append(target(
                d["host"],
                f"/^{esc(item_util)}$/",
                grupo, f"P{n}", alias=_nombre(d, i)))
        return panel_gauge(
            f"{titulo} (%)",
            "Utilizacion del enlace PON (no es cantidad de usuarios; "
            "las ONUs online estan en el detalle).",
            t, pid, grid, links=[detalle])
    if seccion == "wifi":
        radios = _radios(inv)
        if not radios:
            return None
        names = _item_names(inv)
        t, n = [], []
        for idx, (d, i) in enumerate(radios):
            nombre = _nombre(d, i)
            item_clients = names["wifi_clients"].format(band=i["band"])
            t.append(target(d["host"], f"/^{esc(item_clients)}/",
                            grupo, f"C{idx}", alias=nombre))
            n.append(nombre)
        return panel_stat_spark(
            f"{titulo} (clientes)",
            "Clientes asociados a cada radio (cantidad, no porcentaje).",
            t, n, pid, grid, links=[detalle])
    return None


def _panel_volver(hub_uid: str) -> dict:
    return {
        "id": 1, "type": "text", "title": "",
        "gridPos": {"h": 2, "w": 24, "x": 0, "y": 0},
        "options": {"mode": "markdown",
                    "content": f"[\u2190 Volver a Trafico de Red](/d/{hub_uid})"},
    }


def _panel_radios(inv, grupo, pid, grid):
    radios = _radios(inv)
    if not radios:
        return None
    names = _item_names(inv)
    return {
        "id": pid, "type": "timeseries", "title": "Trafico por radio (Mbps)",
        "description": "Throughput de cada radio WiFi, por AP y banda.",
        "datasource": DS_ZBX, "gridPos": grid,
        "targets": [target(d["host"],
                           f"/^{esc(names['wifi_radio'].format(band=i['band']))}$/",
                           grupo, f"R{n}", alias=_nombre(d, i))
                    for n, (d, i) in enumerate(radios)],
        "fieldConfig": {"defaults": {
            "unit": "Mbps", "color": {"mode": "palette-classic"},
            "custom": {
                "axisCenteredZero": False, "axisColorMode": "text",
                "axisPlacement": "auto", "barAlignment": 0,
                "drawStyle": "line", "fillOpacity": 10, "gradientMode": "none",
                "hideFrom": {"legend": False, "tooltip": False, "viz": False},
                "lineInterpolation": "linear", "lineWidth": 1, "pointSize": 4,
                "scaleDistribution": {"type": "linear"}, "showPoints": "never",
                "spanNulls": False, "stacking": {"group": "A", "mode": "none"},
                "thresholdsStyle": {"mode": "off"}},
            "mappings": [], "thresholds": {"mode": "absolute", "steps": [
                {"color": "green", "value": None}]}}, "overrides": []},
        "options": {
            "legend": {"calcs": ["lastNotNull"], "displayMode": "list",
                       "placement": "bottom", "showLegend": True,
                       "sortBy": "Last *", "sortDesc": True},
            "tooltip": {"mode": "multi", "sort": "desc"}},
    }


def generar_hub(inv: dict) -> dict:
    """Dashboard resumen: una tarjeta por dominio, sin series largas.

    Las tarjetas van de a tres por fila (w8). La ultima fila se reparte el
    ancho completo: con una sola tarjeta queda w24 (asi WiFi ocupa todo el
    espacio de la derecha), con dos quedan w12.
    """
    grupo = "/.*/"
    paneles = [fila("Resumen", 1, 0)]
    tarjetas = []
    pid = 2
    for seccion, titulo in SECCIONES:
        card = _card(inv, seccion, titulo, grupo, pid, {"h": 6, "w": 8, "x": 0, "y": 0})
        if card is None:
            continue
        tarjetas.append(card)
        pid += 1
    total = len(tarjetas)
    for i, card in enumerate(tarjetas):
        fila_n = i // 3
        col = i % 3
        en_fila = min(3, total - fila_n * 3)
        ancho = 24 // en_fila
        card["gridPos"] = {"h": 6, "w": ancho, "x": col * ancho,
                           "y": 1 + fila_n * 6}
        paneles.append(card)
    return _dashboard(inv.get("title", "Trafico de Red"), inv["uid"],
                      ["nav", "cliente", "red", "trafico"], paneles)


def generar_detalle(inv: dict, seccion: str, titulo: str):
    """Dashboard de una seccion, con link de vuelta al hub."""
    grupo = "/.*/"
    unidad = inv.get("unit", "Mbps")
    simulated = bool(inv.get("simulated", True))
    names = _item_names(inv)
    enlaces = _enlaces(inv, seccion)
    pons = _pons(inv) if seccion == "pon" else []
    radios = _radios(inv) if seccion == "wifi" else []
    if not enlaces and not pons and not radios:
        return None
    paneles = [_panel_volver(inv["uid"])]
    pid, y = 2, 2
    if seccion == "vlan":
        por_host = {}
        for d, i in enlaces:
            por_host.setdefault(d["host"], (d, []))[1].append(i)
        x = 0
        for host, (dev, ifaces) in por_host.items():
            targets, nombres, kinds = [], [], []
            for n, itf in enumerate(ifaces):
                item_in = names["traffic_in"].format(ifname=itf["ifname"])
                targets.append(target(
                    dev["host"],
                    f"/^{esc(item_in)}$/",
                    grupo, f"V{n}", alias=itf["ifname"]))
                nombres.append(itf["ifname"])
                kinds.append(dev.get("kind"))
            paneles.append(panel_timeseries(
                f"{dev.get('label', host)} - VLANs",
                "Trafico de entrada por VLAN.",
                targets, nombres, kinds, pid,
                {"h": 8, "w": 12, "x": x, "y": y}))
            pid += 1
            x += 12
            if x >= 24:
                x = 0
                y += 8
        return _dashboard(f"Trafico - {titulo}", f"trafico-{seccion}",
                          ["red", "trafico"], paneles)
    if seccion == "pon":
        paneles.append(panel_barras(
            "ONUs online por PON", "ONUs registradas en cada puerto PON.",
            [target(d["host"],
                    f"/^{esc(names['pon_onus'].format(ifname=i['ifname']))}/",
                    grupo, f"P{n}", alias=_nombre(d, i))
             for n, (d, i) in enumerate(pons)],
            "short", pid, {"h": 6, "w": 12, "x": 0, "y": y}))
        pid += 1
        paneles.append(panel_barras(
            "Utilizacion por PON (%)", "Uso de la capacidad de cada PON.",
            [target(d["host"],
                    f"/^{esc(names['utilization'].format(ifname=i['ifname']))}$/",
                    grupo, f"P{n}", alias=_nombre(d, i))
             for n, (d, i) in enumerate(pons)],
            "percent", pid, {"h": 6, "w": 12, "x": 12, "y": y}, capacity=100))
        pid += 1
        y += 6
    if seccion == "wifi":
        paneles.append(panel_barras(
            "Clientes WiFi por radio", "Clientes asociados a cada radio.",
            [target(d["host"],
                    f"/^{esc(names['wifi_clients'].format(band=i['band']))}/",
                    grupo, f"C{n}")
             for n, (d, i) in enumerate(radios)],
            "short", pid, {"h": 6, "w": 12, "x": 0, "y": y}))
        pid += 1
        radio = _panel_radios(inv, grupo, pid, {"h": 6, "w": 12, "x": 12, "y": y})
        if radio:
            paneles.append(radio)
            pid += 1
        y += 6
    x = 0
    alto, ancho = 8, 8
    for dev, itf in enlaces:
        if x + ancho > 24:
            x = 0
            y += alto
        paneles.append(panel_enlace(dev, itf, grupo, pid,
                                    {"h": alto, "w": ancho, "x": x, "y": y},
                                    unidad=unidad, simulated=simulated,
                                    names=names))
        pid += 1
        x += ancho
    return _dashboard(f"Trafico - {titulo}", f"trafico-{seccion}",
                      ["red", "trafico"], paneles)


def _salidas(inv: dict) -> list:
    carpeta = inv.get("folder", "Cliente")
    salida = [(f"{carpeta}/{inv['uid']}.json", generar_hub(inv))]
    for seccion, titulo in SECCIONES:
        detalle = generar_detalle(inv, seccion, titulo)
        if detalle:
            salida.append((f"{carpeta}/trafico-{seccion}.json", detalle))
    return salida


def main() -> int:
    argv = sys.argv[1:]
    check = "--check" in argv
    inventario = INVENTARIO_DEFAULT
    salida = SALIDA_DEFAULT
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--inventario":
            inventario = Path(argv[i + 1])
            i += 2
            continue
        if a.startswith("--inventario="):
            inventario = Path(a.split("=", 1)[1])
            i += 1
            continue
        if a == "--salida":
            salida = Path(argv[i + 1])
            i += 2
            continue
        if a.startswith("--salida="):
            salida = Path(a.split("=", 1)[1])
            i += 1
            continue
        i += 1
    archivos = sorted(inventario.glob("*.yml"))
    if not archivos:
        print(f"ERROR: no hay inventarios en {inventario}")
        return 1
    cambios = 0
    esperados = set()
    for path in archivos:
        inv = yaml.safe_load(path.read_text())
        for rel, dash in _salidas(inv):
            destino = salida / rel
            esperados.add(destino)
            texto = json.dumps(dash, indent=2, ensure_ascii=False) + "\n"
            actual = destino.read_text() if destino.exists() else ""
            if actual != texto:
                cambios += 1
                if not check:
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_text(texto)
                    print(f"generado: {_rel(destino)} "
                          f"({len(dash['panels'])} paneles)")
            elif not check:
                print(f"sin cambios: {_rel(destino)}")
    # Un detalle que dejo de corresponder (seccion vacia o inventario cambiado)
    # se borra: el dashboard es un artefacto generado, no una fuente.
    for path in sorted(salida.rglob("trafico-*.json")):
        if path not in esperados:
            cambios += 1
            if not check:
                path.unlink()
                print(f"eliminado: {_rel(path)}")
    if check and cambios:
        print(f"{cambios} archivo(s) desactualizados: corre gen_trafico.py")
        return 1
    print(f"{'ok' if check else 'listo'}: {len(archivos)} inventario(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
