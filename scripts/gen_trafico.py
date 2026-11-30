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
    ("nucleo", "Nucleo y borde"),
    ("acceso", "Acceso"),
    ("servicios", "Servidores y voz"),
    ("pon", "PON"),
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
                 pid: int, grid: dict, capacity: float = 0) -> dict:
    return {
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


def panel_stat(titulo: str, descripcion: str, target_item: dict, pid: int,
               grid: dict) -> dict:
    return {
        "id": pid,
        "type": "stat",
        "title": titulo,
        "description": descripcion,
        "datasource": DS_ZBX,
        "gridPos": grid,
        "targets": [target_item],
        "fieldConfig": {
            "defaults": {
                "unit": "percent",
                "min": 0,
                "max": 100,
                "color": {"mode": "thresholds"},
                "thresholds": umbrales(100),
                "mappings": [],
            },
            "overrides": [],
        },
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "background",
            "graphMode": "area",
            "justifyMode": "center",
            "orientation": "auto",
            "textMode": "value_and_name",
        },
    }


def fila(titulo: str, pid: int, y: int) -> dict:
    return {"id": pid, "type": "row", "title": titulo, "collapsed": False,
            "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": []}


def generar(inv: dict) -> dict:
    # /.*/ = todos los grupos del Zabbix del sitio. Asi el dashboard no
    # lleva el nombre de un grupo (dato de sitio) y funciona en lab y en
    # cualquier cliente sin regenerar. El plugin no acepta grupo vacio.
    grupo = "/.*/"
    devices = inv["devices"]
    paneles = []
    pid = 1
    y = 0

    # --- fila resumen -------------------------------------------------------
    paneles.append(fila("Resumen", pid, y)); pid += 1
    y += 1
    wans = [(d, i) for d in devices for i in d.get("interfaces", [])
            if i.get("section") == "proveedores"
            and i.get("role") == "wan"]
    x = 0
    for dev, itf in wans[:2]:
        nombre = itf.get("provider") or itf["ifname"]
        paneles.append(panel_stat(
            nombre,
            f'{dev["label"]} {itf["ifname"]} · capacidad {float(itf.get("capacity", 0)):g} Mbps',
            target(dev["host"], f"/^Utilizacion {esc(itf['ifname'])} \\(%\\)$/", grupo),
            pid, {"h": 5, "w": 6, "x": x, "y": y}))
        pid += 1; x += 6

    clientes = []
    for d in devices:
        for i in d.get("interfaces", []):
            if i.get("role") == "wifi":
                clientes.append(target(
                    d["host"], f"/^Clientes WiFi {esc(i['band'])}/", grupo,
                    f"C{len(clientes)}"))
    if clientes:
        paneles.append(panel_barras(
            "Clientes WiFi por radio",
            "Clientes asociados a cada radio (2.4 y 5 GHz) del AP.",
            clientes, "short", pid, {"h": 5, "w": 6, "x": x, "y": y}))
        pid += 1; x += 6

    pons = [(d, i) for d in devices for i in d.get("interfaces", [])
            if i.get("role") == "pon"]
    if pons:
        paneles.append(panel_barras(
            "ONUs online por PON",
            "ONUs registradas en cada puerto PON de la OLT.",
            [target(d["host"], f"/^ONUs online PON {esc(i['ifname'])}/", grupo,
                    f"P{n}") for n, (d, i) in enumerate(pons)],
            "short", pid, {"h": 6, "w": 6, "x": x, "y": y}))
        pid += 1; x += 6

    y += 5

    # --- una fila por seccion, un panel por enlace --------------------------
    for seccion, titulo in SECCIONES:
        enlaces = [(d, i) for d in devices for i in d.get("interfaces", [])
                   if i.get("section") == seccion
                   and i.get("role") not in ("wifi", "pon")]
        if not enlaces:
            continue
        paneles.append(fila(titulo, pid, y)); pid += 1
        y += 1
        x = 0
        alto = 8
        ancho = 8
        for dev, itf in enlaces:
            if x + ancho > 24:
                x = 0
                y += alto
            paneles.append(panel_enlace(dev, itf, grupo, pid,
                                        {"h": alto, "w": ancho, "x": x, "y": y}))
            pid += 1
            x += ancho
        y += alto

    # --- resumenes de PON y WiFi -------------------------------------------
    radios = [(d, i) for d in devices for i in d.get("interfaces", [])
              if i.get("role") == "wifi"]
    if pons or radios:
        paneles.append(fila("PON y WiFi", pid, y)); pid += 1
        y += 1
    if pons:
        paneles.append(panel_barras(
            "Utilizacion por PON (%)",
            "Porcentaje de la capacidad de cada PON que usa la entrada.",
            [target(d["host"], f"/^Utilizacion {esc(i['ifname'])} \\(%\\)$/", grupo,
                    f"P{n}") for n, (d, i) in enumerate(pons)],
            "percent", pid, {"h": 8, "w": 12, "x": 0, "y": y}, capacity=100))
        pid += 1
        if radios:
            paneles.append({
                "id": pid,
                "type": "timeseries",
                "title": "Trafico por radio (Mbps)",
                "description": "Throughput de cada radio WiFi, por AP y banda.",
                "datasource": DS_ZBX,
                "gridPos": {"h": 8, "w": 12, "x": 12, "y": y},
                "targets": [
                    target(d["host"],
                           f"/^Trafico radio {esc(i['band'])} \\(Mbps\\)$/", grupo,
                           f"R{n}")
                    for n, (d, i) in enumerate(radios)],
                "fieldConfig": {"defaults": {
                    "unit": "Mbps", "color": {"mode": "palette-classic"},
                    "custom": {
                        "axisCenteredZero": False, "axisColorMode": "text",
                        "axisPlacement": "auto", "barAlignment": 0,
                        "drawStyle": "line", "fillOpacity": 10,
                        "gradientMode": "none",
                        "hideFrom": {"legend": False, "tooltip": False, "viz": False},
                        "lineInterpolation": "linear", "lineWidth": 1,
                        "pointSize": 4, "scaleDistribution": {"type": "linear"},
                        "showPoints": "never", "spanNulls": False,
                        "stacking": {"group": "A", "mode": "none"},
                        "thresholdsStyle": {"mode": "off"}},
                    "mappings": [], "thresholds": {"mode": "absolute", "steps": [
                        {"color": "green", "value": None}]}},
                    "overrides": []},
                "options": {
                    "legend": {"calcs": ["lastNotNull"], "displayMode": "list",
                               "placement": "bottom", "showLegend": True,
                               "sortBy": "Last *", "sortDesc": True},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
            })
            pid += 1
        y += 8

    return {
        "annotations": {"list": []},
        "editable": False,
        "fiscalYearStartMonth": 0,
        "graphTooltip": 1,
        "id": None,
        "links": NAV,
        "panels": paneles,
        "refresh": "1m",
        "schemaVersion": 39,
        "tags": ["nav", "cliente", "red", "trafico"],
        "templating": {"list": []},
        "time": {"from": "now-6h", "to": "now"},
        "timepicker": {"hidden": False},
        "timezone": "browser",
        "title": inv.get("title", "Trafico de Red"),
        "uid": inv["uid"],
        "version": 1,
        "weekStart": "",
    }


def main() -> int:
    check = "--check" in sys.argv
    archivos = sorted(INVENTARIOS.glob("*.yml"))
    if not archivos:
        print(f"ERROR: no hay inventarios en {INVENTARIOS.relative_to(ROOT)}")
        return 1
    cambios = 0
    for path in archivos:
        inv = yaml.safe_load(path.read_text())
        dash = generar(inv)
        destino = DASH / inv.get("folder", "Cliente") / f'{inv["uid"]}.json'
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
    if check and cambios:
        print(f"{cambios} dashboard(s) desactualizados: corre gen_trafico.py")
        return 1
    print(f"{'ok' if check else 'listo'}: {len(archivos)} inventario(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
