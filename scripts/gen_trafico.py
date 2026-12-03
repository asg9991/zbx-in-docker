#!/usr/bin/env python3
"""Genera el dashboard "Trafico de Red" desde el inventario de enlaces.

Entrada: docker/observability/trafico/<slug>.yml (equipos e interfaces).
Salida:  docker/observability/grafana/dashboards/<folder>/<uid>.json

Un panel por enlace (in/out con umbrales sobre la capacidad contratada), una
fila por seccion del inventario y resumenes de PON y WiFi. Ningun panel filtra
`/.*/`: cada uno consulta un host y un item exactos, asi el dashboard no mezcla
equipos. El mismo inventario alimenta al simulador.

Uso: python3 scripts/gen_trafico.py [--check]
"""

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
INVENTARIOS = ROOT / "docker/observability/trafico"
DASH = ROOT / "docker/observability/grafana/dashboards"

SECCIONES = [
    ("proveedores", "Proveedores"),
    ("nucleo", "Nodos y enlaces"),
    ("acceso", "Acceso"),
    ("servicios", "Servidores y voz"),
    ("pon", "PON / OLT"),
    ("wifi", "WiFi"),
]

DS_ZBX = {"type": "alexanderzobnin-zabbix-datasource", "uid": "zabbix"}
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


def target(host: str, item_regex: str, grupo: str, refid: str = "A") -> dict:
    """Target del datasource Zabbix con host e item exactos."""
    return {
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


def umbrales(capacity: float) -> dict:
    steps = [{"color": "green", "value": None}]
    if capacity:
        steps.append({"color": "orange", "value": round(capacity * 0.8, 2)})
        steps.append({"color": "red", "value": round(capacity * 0.95, 2)})
    return {"mode": "absolute", "steps": steps}


def panel_enlace(dev: dict, itf: dict, grupo: str, pid: int,
                 grid: dict) -> dict:
    nombre = f'{dev["label"]} - {itf["ifname"]}'
    capacidad = float(itf.get("capacity") or 0)
    detalle = []
    if itf.get("provider"):
        detalle.append(f'proveedor {itf["provider"]}')
    if capacidad:
        detalle.append(f'capacidad {capacidad:g} Mbps')
    if itf.get("role"):
        detalle.append(f'rol {itf["role"]}')
    return {
        "id": pid,
        "type": "timeseries",
        "title": nombre,
        "description": "Enlace simulado. " + " · ".join(detalle).capitalize() + ".",
        "datasource": DS_ZBX,
        "gridPos": grid,
        "targets": [
            target(dev["host"], f"/^Trafico entrada {esc(itf['ifname'])} \\(Mbps\\)$/",
                   grupo, "A"),
            target(dev["host"], f"/^Trafico salida {esc(itf['ifname'])} \\(Mbps\\)$/",
                   grupo, "B"),
        ],
        "fieldConfig": {
            "defaults": {
                "unit": "Mbps",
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
                 links: list | None = None) -> dict:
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
                "color": {"mode": "thresholds"},
                "thresholds": umbrales(capacity),
                "mappings": [],
            },
            "overrides": [],
        },
        "options": {
            "displayMode": "gradient",
            "valueMode": "color",
            "orientation": "horizontal",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "showUnfilled": True,
            "namePlacement": "top",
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


def _card(inv, seccion, titulo, grupo, pid, grid):
    """Tarjeta resumen de una seccion, con link a su dashboard de detalle."""
    detalle = {"title": f"Ver detalle de {titulo.lower()}",
               "url": f"/d/trafico-{seccion}"}
    if seccion == "pon":
        pons = _pons(inv)
        if not pons:
            return None
        return panel_barras(
            titulo, "ONUs registradas en cada PON de la OLT.",
            [target(d["host"], f"/^ONUs online PON {esc(i['ifname'])}/", grupo,
                    f"P{n}") for n, (d, i) in enumerate(pons)],
            "short", pid, grid, links=[detalle])
    if seccion == "wifi":
        radios = _radios(inv)
        if not radios:
            return None
        return panel_barras(
            titulo, "Clientes asociados a cada radio WiFi.",
            [target(d["host"], f"/^Clientes WiFi {esc(i['band'])}/", grupo,
                    f"C{n}") for n, (d, i) in enumerate(radios)],
            "short", pid, grid, links=[detalle])
    enlaces = _enlaces(inv, seccion)
    if not enlaces:
        return None
    return panel_barras(
        titulo, "Utilizacion de los enlaces de la seccion (capacidad contratada).",
        [target(d["host"], f"/^Utilizacion {esc(i['ifname'])} \\(%\\)$/", grupo,
                f"U{n}") for n, (d, i) in enumerate(enlaces)],
        "percent", pid, grid, capacity=100, links=[detalle])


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
    return {
        "id": pid, "type": "timeseries", "title": "Trafico por radio (Mbps)",
        "description": "Throughput de cada radio WiFi, por AP y banda.",
        "datasource": DS_ZBX, "gridPos": grid,
        "targets": [target(d["host"], f"/^Trafico radio {esc(i['band'])} \\(Mbps\\)$/",
                           grupo, f"R{n}") for n, (d, i) in enumerate(radios)],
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
    """Dashboard resumen: una tarjeta por dominio, sin series largas."""
    grupo = "/.*/"
    paneles = [fila("Resumen", 1, 0)]
    pid, x, y = 2, 0, 1
    for seccion, titulo in SECCIONES:
        card = _card(inv, seccion, titulo, grupo, pid, {"h": 6, "w": 8, "x": x, "y": y})
        if card is None:
            continue
        paneles.append(card)
        pid += 1
        x += 8
        if x >= 24:
            x = 0
            y += 6
    return _dashboard(inv.get("title", "Trafico de Red"), inv["uid"],
                      ["nav", "cliente", "red", "trafico"], paneles)


def generar_detalle(inv: dict, seccion: str, titulo: str):
    """Dashboard de una seccion, con link de vuelta al hub."""
    grupo = "/.*/"
    enlaces = _enlaces(inv, seccion)
    pons = _pons(inv) if seccion == "pon" else []
    radios = _radios(inv) if seccion == "wifi" else []
    if not enlaces and not pons and not radios:
        return None
    paneles = [_panel_volver(inv["uid"])]
    pid, y = 2, 2
    if seccion == "pon":
        paneles.append(panel_barras(
            "ONUs online por PON", "ONUs registradas en cada puerto PON.",
            [target(d["host"], f"/^ONUs online PON {esc(i['ifname'])}/", grupo,
                    f"P{n}") for n, (d, i) in enumerate(pons)],
            "short", pid, {"h": 6, "w": 12, "x": 0, "y": y}))
        pid += 1
        paneles.append(panel_barras(
            "Utilizacion por PON (%)", "Uso de la capacidad de cada PON.",
            [target(d["host"], f"/^Utilizacion {esc(i['ifname'])} \\(%\\)$/", grupo,
                    f"P{n}") for n, (d, i) in enumerate(pons)],
            "percent", pid, {"h": 6, "w": 12, "x": 12, "y": y}, capacity=100))
        pid += 1
        y += 6
    if seccion == "wifi":
        paneles.append(panel_barras(
            "Clientes WiFi por radio", "Clientes asociados a cada radio.",
            [target(d["host"], f"/^Clientes WiFi {esc(i['band'])}/", grupo, f"C{n}")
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
                                    {"h": alto, "w": ancho, "x": x, "y": y}))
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
    check = "--check" in sys.argv
    archivos = sorted(INVENTARIOS.glob("*.yml"))
    if not archivos:
        print(f"ERROR: no hay inventarios en {INVENTARIOS.relative_to(ROOT)}")
        return 1
    cambios = 0
    esperados = set()
    for path in archivos:
        inv = yaml.safe_load(path.read_text())
        for rel, dash in _salidas(inv):
            destino = DASH / rel
            esperados.add(destino)
            texto = json.dumps(dash, indent=2, ensure_ascii=False) + "\n"
            actual = destino.read_text() if destino.exists() else ""
            if actual != texto:
                cambios += 1
                if not check:
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_text(texto)
                    print(f"generado: {destino.relative_to(ROOT)} "
                          f"({len(dash['panels'])} paneles)")
            elif not check:
                print(f"sin cambios: {destino.relative_to(ROOT)}")
    # Un detalle que dejo de corresponder (seccion vacia o inventario cambiado)
    # se borra: el dashboard es un artefacto generado, no una fuente.
    for path in sorted(DASH.rglob("trafico-*.json")):
        if path not in esperados:
            cambios += 1
            if not check:
                path.unlink()
                print(f"eliminado: {path.relative_to(ROOT)}")
    if check and cambios:
        print(f"{cambios} archivo(s) desactualizados: corre gen_trafico.py")
        return 1
    print(f"{'ok' if check else 'listo'}: {len(archivos)} inventario(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
