#!/usr/bin/env python3
"""Genera el dashboard "Estado de la Red" desde servicios.yml.

Arriba, un semaforo por servicio (estado derivado de los problemas de sus
hosts: 0 = sin problemas, 1 = degradado, 2 = critico). Abajo, la salud de la
red: problemas graves, avisos, equipos caidos, que esta pasando ahora, eventos
de las ultimas 24 h y ultimos avisos de los equipos.

Los paneles de salud son fijos y viven en
`docker/observability/grafana/panels/red-salud.json`; este script los coloca
debajo de los semaforos.

Uso: python3 scripts/gen_servicios.py [servicios.yml] [--resolve]
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/observability"))
import clases as cat  # noqa: E402
import queries  # noqa: E402

API_URL = os.getenv("ZBX_API_URL", "http://127.0.0.1/api_jsonrpc.php")
CLASES = ROOT / "docker/observability/clases/clases.yaml"
SALIDA = ROOT / "docker/observability/grafana/dashboards/Cliente/estado-servicio.json"
PANELES_RED = ROOT / "docker/observability/grafana/panels/red-salud.json"

NAV = [
    {"type": "dashboards", "title": "Estado General", "tags": ["nav", "cliente"],
     "asDropdown": True, "icon": "user", "includeVars": False, "keepTime": True,
     "targetBlank": False},
    {"type": "dashboards", "title": "Técnico", "tags": ["nav", "tecnico"],
     "asDropdown": True, "icon": "wrench", "includeVars": False, "keepTime": True,
     "targetBlank": False},
    {"type": "dashboards", "title": "Mapas", "tags": ["nav", "mapa"],
     "asDropdown": True, "icon": "sitemap", "includeVars": False, "keepTime": True,
     "targetBlank": False},
]


def token() -> str:
    tok = os.getenv("ZBX_API_TOKEN", "")
    if tok:
        return tok
    env = ROOT / "docker/.env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("ZBX_API_TOKEN="):
                return line.split("=", 1)[1].strip()
    return ""


def resolver(nombres):
    body = {"jsonrpc": "2.0", "method": "host.get",
            "params": {"output": ["hostid", "host"],
                       "filter": {"host": list(nombres)}}, "id": 1}
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json-rpc",
                 "Authorization": f"Bearer {token()}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())
    if "error" in data:
        sys.exit(f"ERROR resolviendo hosts: {data['error']}")
    return {h["host"]: h["hostid"] for h in data["result"]}


def cargar_reglas():
    """{clase: {patrones, critico, degradado}} desde el catálogo único."""
    _, clases, reglas, _ = cat.cargar(CLASES)
    out = {}
    for cid, clase in clases.items():
        if cid == "desconocido" or cid not in reglas:
            continue
        if not clase["patrones"]:
            continue
        out[cid] = {
            "patrones": clase["patrones"],
            "critico": int(reglas[cid].get("critico", 5)),
            "degradado": int(reglas[cid].get("degradado", 3)),
        }
    return out


def condicion(sev: int, patrones) -> str:
    """Expresión JSONata: problemas con severidad >= sev y nombre que matchea."""
    return (f"$count(result[$number(severity) >= {sev} and "
            f"{cat.jsonata_nombre_en(patrones)}])")


def raiz_estado(idx: int, reglas_servicio: dict, patrones_conocidos,
                regla_desconocido: dict) -> str:
    """Estado del servicio: reglas por clase + desconocidos de severidad Alta+.

    Un problema que no matchea ninguna clase no puede dejar el servicio en
    verde si su severidad es Alta o superior. Los avisos desconocidos no
    mueven el semáforo (control de ruido), igual que en `digest.py`.
    """
    ramas_critico = [condicion(r["critico"], r["patrones"])
                     for r in reglas_servicio.values()]
    ramas_degradado = [condicion(r["degradado"], r["patrones"])
                       for r in reglas_servicio.values()]
    crit = " or ".join(f"{c} > 0" for c in ramas_critico)
    degr = " or ".join(f"{d} > 0" for d in ramas_degradado) or "false"

    sev_desc = int(regla_desconocido["critico"])
    altos = f"$count(result[$number(severity) >= {sev_desc}])"
    altos_conocidos = condicion(sev_desc, patrones_conocidos)
    desconocido_alto = f"{altos} > {altos_conocidos}"
    crit = f"({crit}) or {desconocido_alto}" if crit else desconocido_alto

    return (f'$map([1], function($x){{ {{"e_{idx}": ({crit}) ? 2 : ({degr} ? 1 : 0), '
            f'"estado_{idx}": ({crit}) ? "Crítico" : ({degr} ? "Degradado" : "OK"), '
            f'"n_{idx}": $string($count(result)) & " problemas"}} }})')


def estado_target(hostids, idx: int, reglas: dict, patrones_conocidos,
                  regla_desconocido: dict) -> dict:
    t = queries.target("problemas_host")
    body = {"jsonrpc": "2.0", "method": "problem.get", "params": {
        "output": ["eventid", "name", "severity"],
        "hostids": list(hostids), "recent": False, "limit": 200}, "id": 1}
    t.update({
        "refId": f"s{idx}",
        "root_selector": raiz_estado(idx, reglas, patrones_conocidos,
                                     regla_desconocido),
        "url_options": {"method": "POST", "data": json.dumps(body),
                        "headers": [{"key": "Content-Type", "value": "application/json-rpc"}]},
        "columns": [
            {"selector": f"e_{idx}", "text": f"e_{idx}", "type": "number"},
            {"selector": f"estado_{idx}", "text": f"estado_{idx}", "type": "string"},
            {"selector": f"n_{idx}", "text": f"n_{idx}", "type": "string"},
        ],
    })
    return t


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    resolve = "--resolve" in sys.argv
    src = Path(args[0]) if args else \
        ROOT / "docker/observability/clases/servicios-lab.yml"
    cfg = yaml.safe_load(src.read_text())
    servicios = cfg["servicios"]

    if resolve:
        faltan = {h for s in servicios for h in s.get("hosts", [])}
        ids = resolver(faltan)
        for s in servicios:
            s["hostids"] = [ids.get(h, "") for h in s.get("hosts", [])]
            if any(not i for i in s["hostids"]):
                sys.exit(f"ERROR: servicio {s['nombre']} con host inexistente")
    elif not all(s.get("hostids") for s in servicios):
        sys.exit("ERROR: faltan hostids; usá --resolve")

    base = cargar_reglas()
    _, _, _, regla_desconocido = cat.cargar(CLASES)
    # Union de patrones de las clases CON regla: una clase sin regla se trata
    # como desconocida, igual que en digest.py.
    patrones_conocidos = [p for r in base.values() for p in r["patrones"]]
    # Separador visual: los servicios de negocio van arriba, con tarjetas
    # grandes; los problemas/avisos van en otra fila, mas compactos.
    paneles = [{"id": 100, "type": "row", "title": "Servicios críticos",
                "collapsed": False,
                "gridPos": {"h": 1, "w": 24, "x": 0, "y": 0}, "panels": []}]
    targets, elementos = [], []
    for i, s in enumerate(servicios):
        reglas = {}
        for cid, r in base.items():
            override = (s.get("reglas") or {}).get(cid)
            reglas[cid] = {"patrones": r["patrones"],
                           "critico": int(override["critico"]) if override else r["critico"],
                           "degradado": int(override["degradado"]) if override else r["degradado"]}
        targets.append(estado_target(s["hostids"], i, reglas,
                                     patrones_conocidos, regla_desconocido))
        # 5 tarjetas en una sola fila: ocupan todo el ancho y no dejan
        # huecos ni una segunda fila a medio llenar.
        x, y = 10 + i * 315, 10
        elementos.append({
            "type": "text", "name": f"bg_{i}",
            "placement": {"left": x, "top": y, "width": 300, "height": 120},
            "config": {"text": {"mode": "fixed", "fixed": " "}, "size": 1,
                       "align": "center", "valign": "middle"},
            "background": {"color": {"field": f"e_{i}"}},
        })
        elementos.append({
            "type": "text", "name": f"nm_{i}",
            "placement": {"left": x + 16, "top": y + 16, "width": 268, "height": 26},
            "config": {"text": {"mode": "fixed", "fixed": s["nombre"]},
                       "size": 18, "align": "left", "valign": "middle",
                       "color": {"fixed": "#ffffff"}},
        })
        elementos.append({
            "type": "text", "name": f"st_{i}",
            "placement": {"left": x + 16, "top": y + 46, "width": 268, "height": 58},
            "config": {"text": {"mode": "field", "field": f"estado_{i}"},
                       "size": 32, "align": "left", "valign": "middle",
                       "color": {"fixed": "#ffffff"}},
        })

    paneles.append({
        "id": 1, "type": "canvas", "title": "",
        "description": ("Estado de negocio por servicio: nombre y estado en la "
                        "misma tarjeta, fondo por color de estado."),
        "datasource": {"type": "yesoreyeram-infinity-datasource", "uid": "zabbix-api"},
        "gridPos": {"h": 6, "w": 24, "x": 0, "y": 1},
        "targets": targets,
        "fieldConfig": {"defaults": {}, "overrides": [
            {"matcher": {"id": "byName", "options": f"e_{i}"},
             "properties": [
                 {"id": "color", "value": {"mode": "thresholds"}},
                 {"id": "thresholds", "value": {"mode": "absolute", "steps": [
                     {"color": "green", "value": None},
                     {"color": "orange", "value": 1},
                     {"color": "red", "value": 2}]}}]}
            for i in range(len(servicios))]},
        "options": {"inlineEditing": False, "panZoom": False,
                    "showAdvancedTypes": False, "zoomToContent": True,
                    "root": {"name": "root", "type": "frame",
                             "elements": elementos},
                    "tooltip": {"mode": "single"}},
    })

    # Salud de la red debajo de los semaforos: paneles fijos del fragmento.
    y_red = 7
    for panel in json.loads(PANELES_RED.read_text()):
        panel["gridPos"]["y"] += y_red
        paneles.append(panel)

    dash = {
        "annotations": {"list": []}, "editable": False, "fiscalYearStartMonth": 0,
        "graphTooltip": 1, "id": None, "links": NAV, "panels": paneles,
        "refresh": "1m", "schemaVersion": 39, "tags": ["nav", "cliente", "servicios"],
        "templating": {"list": []}, "time": {"from": "now-24h", "to": "now"},
        "timepicker": {"hidden": True}, "timezone": "browser",
        "title": "Estado de la Red", "uid": "estado-servicio", "version": 1, "weekStart": "",
    }
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(dash, indent=2, ensure_ascii=False) + "\n")
    print(f"{SALIDA.relative_to(ROOT)}: {len(servicios)} servicios + salud de red "
          f"-> uid estado-servicio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
