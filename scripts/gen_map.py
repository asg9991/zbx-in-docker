#!/usr/bin/env python3
"""Genera el dashboard de mapa de red (Canvas) desde un topology.yml.

Cada nodo tiene su propia consulta (`estado_host`) con campos de color unicos
(`c_<i>`), porque Canvas resuelve el campo por nombre recorriendo los frames:
asi cada elemento toma SU estado y no el del primero. Ademas se consulta el
trafico de entrada total (`t_<i>`) para mostrarlo en la tarjeta.

Layout: columnas por `level` (0 = izquierda), bandas por zona y tarjetas con
icono, nombre, estado y trafico. Cada nodo enlaza a su detalle (problemas,
trafico y logs) y al panel de trafico completo.

Uso: python3 scripts/gen_map.py [topology.yml]... [--resolve] [--check]
     [--mapas <dir>] [--salida <dir>]
"""

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/observability"))
import queries  # noqa: E402


def _api_url() -> str:
    """URL de la API: entorno, docker/.env del sitio, o loopback del lab."""
    url = os.getenv("ZBX_API_URL", "")
    if url:
        return url
    env = ROOT / "docker/.env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("ZBX_API_URL="):
                return line.split("=", 1)[1].strip()
    return "http://127.0.0.1/api_jsonrpc.php"


def _token() -> str:
    tok = os.getenv("ZBX_API_TOKEN", "")
    if tok:
        return tok
    env = ROOT / "docker/.env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("ZBX_API_TOKEN="):
                return line.split("=", 1)[1].strip()
    return ""


def resolver_hostids(nombres) -> dict:
    """Resuelve nombre -> hostid contra la API de Zabbix."""
    tok = _token()
    if not tok:
        sys.exit("ERROR: falta ZBX_API_TOKEN para --resolve")
    body = {"jsonrpc": "2.0", "method": "host.get",
            "params": {"output": ["hostid", "host"],
                       "filter": {"host": list(nombres)}}, "id": 1}
    req = urllib.request.Request(_api_url(), data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json-rpc",
                 "Authorization": f"Bearer {tok}"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    if "error" in data:
        sys.exit(f"ERROR resolviendo hosts: {data['error']}")
    return {h["host"]: h["hostid"] for h in data["result"]}


def _texto(nombre: str, pos: dict, config: dict, **extra) -> dict:
    el = {"type": "text", "name": nombre, "placement": pos, "config": config}
    el.update(extra)
    return el


def generar(topo_path: Path, resolve: bool, salida: Path, check: bool) -> dict:
    cfg = yaml.safe_load(topo_path.read_text())
    nodes = cfg["nodes"]
    edges = cfg.get("edges", [])
    zones = cfg.get("zones", [])
    slug = re.sub(r"[^a-z0-9]+", "-",
                  (cfg.get("slug") or cfg.get("name") or topo_path.stem).lower()).strip("-")
    uid = f"mapa-{slug}"
    trafico = bool(cfg.get("trafico", True))

    if resolve:
        faltan = [n["name"] for n in nodes
                  if not n.get("hostid") and not n.get("hostless")]
        if faltan:
            ids = resolver_hostids(faltan)
            for n in nodes:
                if not n.get("hostid") and not n.get("hostless"):
                    n["hostid"] = ids.get(n["name"], "")
                    if not n["hostid"]:
                        sys.exit(f"ERROR: host '{n['name']}' no existe en Zabbix")

    layout = cfg.get("layout", {})
    node_w = int(layout.get("node_w", 176))
    node_h = int(layout.get("node_h", 72))
    icon_size = int(layout.get("icon_size", 26))
    x_gap = int(layout.get("x_gap", 236))
    y_gap = int(layout.get("y_gap", 24))
    ox = int(layout.get("origin_x", 30))
    oy = int(layout.get("origin_y", 72))
    pad = int(layout.get("zone_pad", 22))
    line_color = layout.get("line_color", "#3c5168")
    line_size = float(layout.get("line_size", 1.5))
    zone_default = layout.get("zone_color", "#111a24")

    columnas = {}
    for n in nodes:
        columnas.setdefault(int(n.get("level", 0)), []).append(n)
    filas_max = max(len(v) for v in columnas.values())
    alto_max = filas_max * (node_h + y_gap) - y_gap
    posiciones = {}
    for nivel, grupo in columnas.items():
        alto_col = len(grupo) * (node_h + y_gap) - y_gap
        y0 = oy + (alto_max - alto_col) // 2
        for idx, n in enumerate(grupo):
            posiciones[n["name"]] = (ox + nivel * x_gap, y0 + idx * (node_h + y_gap))

    por_nombre = {n["name"]: n for n in nodes}
    salientes = {}
    for src, dst in edges:
        if src not in por_nombre or dst not in por_nombre:
            sys.exit(f"ERROR: arista con nodo desconocido: {src} -> {dst}")
        salientes.setdefault(src, []).append(dst)

    elementos, targets = [], []

    # --- zonas: banda de fondo + titulo ------------------------------------
    for i, zona in enumerate(zones):
        desde = int(zona.get("from", 0))
        hasta = int(zona.get("to", desde))
        x = ox + desde * x_gap - pad
        ancho = (hasta - desde) * x_gap + node_w + 2 * pad
        elementos.append(_texto(
            f"zone_{i}",
            {"left": x, "top": oy - 34, "width": ancho, "height": alto_max + 34},
            {"text": {"mode": "fixed", "fixed": " "}, "size": 1,
             "align": "center", "valign": "middle"},
            background={"color": {"fixed": zona.get("color", zone_default)}}))
        elementos.append(_texto(
            f"ztitle_{i}",
            {"left": x + 12, "top": oy - 32, "width": ancho - 24, "height": 20},
            {"text": {"mode": "fixed", "fixed": zona.get("title", "")},
             "size": 13, "align": "left", "valign": "middle",
             "color": {"fixed": "#8aa0b8"}}))

    elementos.append(_texto(
        "leyenda", {"left": ox, "top": 8, "width": 1400, "height": 20},
        {"text": {"mode": "fixed",
                  "fixed": ("Verde = sin problemas · Rojo = con problemas activos · "
                            "Clic en un equipo = problemas, trafico y logs")},
         "size": 12, "align": "left", "valign": "middle",
         "color": {"fixed": "#93a4b8"}}))

    # --- nodos: tarjeta con icono, estado y trafico ------------------------
    for i, node in enumerate(nodes):
        nombre = node["name"]
        x, y = posiciones[nombre]
        hostid = str(node.get("hostid", ""))
        sin_host = bool(node.get("hostless"))
        if not hostid and not sin_host:
            sys.exit(f"ERROR: el nodo {nombre} no tiene hostid (usa --resolve)")
        if not sin_host:
            targets.append(queries.estado_host(hostid, i))
            if trafico:
                targets.append(queries.trafico_host(hostid, i))
        etiqueta = node.get("label", nombre)
        if sin_host:
            enlaces = []
        else:
            enlaces = [
                {"title": f"Problemas, trafico y logs de {nombre}",
                 "url": f"/d/equipo?var-host={nombre}&var-hostid={hostid}"},
                {"title": "Panel de trafico completo",
                 "url": "/d/red-capacidad"},
            ]
        icono = f"img/icons/unicons/{node['icon']}.svg" if node.get("icon") else None

        tarjeta = _texto(
            f"bg_{nombre}",
            {"left": x, "top": y, "width": node_w, "height": node_h},
            {"text": {"mode": "fixed", "fixed": " "}, "size": 1,
             "align": "center", "valign": "middle"},
            background={"color": {"fixed": "#16202c"}},
            border={"color": {"fixed": "#2b3a4b"}, "width": 1},
            links=enlaces)
        elementos.append(tarjeta)

        if icono:
            relleno = ({"fixed": "#5f6b7a"} if sin_host
                       else {"field": f"c_{i}"})
            elementos.append({
                "type": "icon", "name": f"ic_{nombre}",
                "placement": {"left": x + 10, "top": y + 12,
                              "width": icon_size, "height": icon_size},
                "config": {"path": {"mode": "fixed", "fixed": icono},
                           "fill": relleno},
                "links": enlaces,
            })

        elementos.append(_texto(
            f"nm_{nombre}",
            {"left": x + 10 + (icon_size + 8 if icono else 0), "top": y + 10,
             "width": node_w - 20 - (icon_size + 8 if icono else 0), "height": 24},
            {"text": {"mode": "fixed", "fixed": etiqueta}, "size": 14,
             "align": "left", "valign": "middle", "color": {"fixed": "#e6edf3"}},
            links=enlaces))
        estado_cfg = ({"text": {"mode": "fixed", "fixed": "sin monitoreo"}}
                      if sin_host
                      else {"text": {"mode": "field", "field": f"s_{i}"}})
        elementos.append(_texto(
            f"st_{nombre}",
            {"left": x + 10 + (icon_size + 8 if icono else 0), "top": y + 32,
             "width": node_w - 20 - (icon_size + 8 if icono else 0), "height": 18},
            dict(estado_cfg, size=11, align="left", valign="middle",
                 color={"fixed": "#9fb3c8"}),
            links=enlaces))
        trafico_cfg = ({"text": {"mode": "field", "field": f"t_{i}"}}
                       if (not sin_host and trafico)
                       else {"text": {"mode": "fixed", "fixed": "—"}})
        elementos.append(_texto(
            f"tr_{nombre}",
            {"left": x + 10, "top": y + node_h - 22, "width": node_w - 20,
             "height": 18},
            dict(trafico_cfg, size=11, align="left", valign="middle",
                 color={"fixed": "#7cc4ff"}),
            links=enlaces))

        if nombre in salientes:
            tarjeta["connections"] = [
                {"source": {"x": 1, "y": 0}, "target": {"x": -1, "y": 0},
                 "targetName": f"bg_{dst}", "path": "straight",
                 "color": {"fixed": line_color},
                 "size": {"fixed": line_size, "min": 1, "max": 3},
                 "lineStyle": {"fill": "solid"}}
                for dst in salientes[nombre]
            ]

    descripcion = ("Verde = sin problemas activos. Rojo = tiene problemas. "
                   "El trafico es la entrada total del equipo. Cada equipo "
                   "consulta su propio estado y trafico.")
    if not trafico:
        descripcion = ("Verde = sin problemas activos. Rojo = tiene problemas. "
                       "Solo equipos monitoreados; el trafico esta en el "
                       "dashboard de trafico.")
    canvas = {
        "type": "canvas", "title": cfg.get("title", "Mapa de red"),
        "description": descripcion,
        "id": 1,
        "datasource": {"type": "yesoreyeram-infinity-datasource", "uid": "zabbix-api"},
        "gridPos": {"h": 22, "w": 24, "x": 0, "y": 0},
        "targets": targets,
        "fieldConfig": {"defaults": {}, "overrides": [
            {"matcher": {"id": "byName", "options": f"c_{i}"},
             "properties": [
                 {"id": "color", "value": {"mode": "thresholds"}},
                 {"id": "thresholds", "value": {"mode": "absolute", "steps": [
                     {"color": "green", "value": None}, {"color": "red", "value": 1}]}}]}
            for i, n in enumerate(nodes) if not n.get("hostless")]},
        "options": {"inlineEditing": False, "panZoom": True, "showAdvancedTypes": False,
                    "zoomToContent": True,
                    "root": {"name": "root", "type": "frame", "elements": elementos},
                    "tooltip": {"mode": "single"}},
    }

    detalle = queries.problemas_de(
        [str(n["hostid"]) for n in nodes if n.get("hostid")])
    tab = {
        "type": "table", "title": "Problemas de los equipos del mapa", "id": 2,
        "datasource": {"type": "yesoreyeram-infinity-datasource", "uid": "zabbix-api"},
        "gridPos": {"h": 8, "w": 24, "x": 0, "y": 22},
        "targets": [detalle],
        "options": {"cellHeight": "sm", "showHeader": True,
                    "footer": {"countRows": True, "fields": "", "reducer": ["count"], "show": True},
                    "sortBy": [{"desc": True, "displayName": "Gravedad"}]},
        "fieldConfig": {"defaults": {
            "custom": {"align": "auto", "cellOptions": {"type": "auto"}, "inspect": False},
            "mappings": [], "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]}},
            "overrides": [
                {"matcher": {"id": "byName", "options": "Gravedad"}, "properties": [
                    {"id": "mappings", "value": [
                        {"type": "value", "options": {"0": {"text": "Sin clasificar", "color": "text", "index": 0}}},
                        {"type": "value", "options": {"1": {"text": "Informacion", "color": "blue", "index": 1}}},
                        {"type": "value", "options": {"2": {"text": "Aviso", "color": "semi-dark-yellow", "index": 2}}},
                        {"type": "value", "options": {"3": {"text": "Media", "color": "semi-dark-orange", "index": 3}}},
                        {"type": "value", "options": {"4": {"text": "Alta", "color": "semi-dark-red", "index": 4}}},
                        {"type": "value", "options": {"5": {"text": "Desastre", "color": "dark-red", "index": 5}}}]},
                    {"id": "custom.cellOptions", "value": {"type": "color-background"}},
                    {"id": "custom.width", "value": 140}]},
                {"matcher": {"id": "byName", "options": "Antiguedad"},
                 "properties": [{"id": "custom.width", "value": 120}]}]},
    }

    links = [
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
    dash = {
        "annotations": {"list": []}, "editable": False, "fiscalYearStartMonth": 0,
        "graphTooltip": 1, "id": None, "links": links, "panels": [canvas, tab],
        "refresh": "1m", "schemaVersion": 39, "tags": ["nav", "mapa", "red"],
        "templating": {"list": []}, "time": {"from": "now-1h", "to": "now"},
        "timepicker": {"hidden": False}, "timezone": "browser",
        "title": cfg.get("title", "Mapa de red"), "uid": uid, "version": 1,
        "weekStart": "",
    }
    destino = salida / cfg.get("folder", "Tecnico") / f"mapa-{slug}.json"
    texto = json.dumps(dash, indent=2, ensure_ascii=False) + "\n"
    cambio = False
    if check:
        actual = destino.read_text() if destino.exists() else ""
        cambio = actual != texto
    else:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto)
    return {"uid": uid, "title": dash["title"], "destino": destino,
            "nodos": len(nodes), "aristas": len(edges), "zonas": len(zones),
            "cambio": cambio}


def _rel(path: Path) -> str:
    """Ruta legible aunque `--salida` apunte fuera del repo."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def main() -> int:
    argv = sys.argv[1:]
    resolve = "--resolve" in argv
    check = "--check" in argv
    mapas = ROOT / "docker/observability/maps"
    salida = ROOT / "docker/observability/grafana/dashboards-site"
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--mapas":
            mapas = Path(argv[i + 1])
            i += 2
            continue
        if a.startswith("--mapas="):
            mapas = Path(a.split("=", 1)[1])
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
        if not a.startswith("--"):
            pos.append(a)
        i += 1
    archivos = [Path(a) for a in pos] if pos else sorted(mapas.glob("*.yml"))
    cambios = 0
    for f in archivos:
        r = generar(f, resolve, salida, check)
        if r.get("cambio"):
            cambios += 1
            print(f"desactualizado: {_rel(r['destino'])}")
        else:
            print(f"{_rel(r['destino'])}: {r['nodos']} nodos, "
                  f"{r['aristas']} aristas, {r['zonas']} zonas -> {r['uid']}")
    if check and cambios:
        print(f"{cambios} mapa(s) desactualizados: corré gen_map.py")
        return 1
    print(f"{'ok' if check else 'listo'}: {len(archivos)} mapa(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
