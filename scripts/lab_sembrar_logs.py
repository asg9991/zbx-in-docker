#!/usr/bin/env python3
"""Siembra historica de logs del lab en Loki.

Por que existe: los dashboards de eventos necesitan ~24 h de syslog para no
quedar vacios, pero el backfill normal del simulador pasa por rsyslog y Loki
rechaza entradas viejas insertadas despues de una mas nueva ("entry too far
behind"). Este script escribe directo al push API de Loki con un `filename`
propio (stream aparte), asi no choca con el stream vivo.

Se corre DENTRO del contenedor del simulador, que ya tiene Python y acceso a
Loki por la red interna:

    docker exec -i lab-simulator python3 - --horas 24 < scripts/lab_sembrar_logs.py

Repetirlo duplica lineas: la siembra se hace una vez (o sobre un Loki limpio).
El catalogo de eventos y el volumen por equipo salen de
/etc/lab-sim/scenarios.yml (el mismo que usa el simulador).
"""

import argparse
import json
import os
import random
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import yaml

SCENARIOS = os.getenv("LAB_SCENARIOS", "/etc/lab-sim/scenarios.yml")
SEVERIDAD = {"emerg": 0, "alert": 1, "crit": 2, "err": 3,
             "warning": 4, "notice": 5, "info": 6, "debug": 7}


def main() -> int:
    ap = argparse.ArgumentParser(description="Siembra syslog historico en Loki.")
    ap.add_argument("--horas", type=int, default=24,
                    help="ventana hacia atras a sembrar (default 24)")
    ap.add_argument("--site", default=os.getenv("SITE", "lab"))
    ap.add_argument("--loki", default=os.getenv("LOKI_URL", "http://loki:3100"))
    ap.add_argument("--seed", type=int, default=7, help="semilla del generador")
    args = ap.parse_args()
    if args.horas <= 0:
        print("ERROR: --horas tiene que ser > 0", file=sys.stderr)
        return 2

    random.seed(args.seed)
    with open(SCENARIOS, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    syslog = cfg.get("syslog", {})
    events = syslog.get("events", {})
    devices = syslog.get("devices", [])
    if not events or not devices:
        print(f"ERROR: {SCENARIOS} no tiene syslog.events/devices", file=sys.stderr)
        return 1

    ahora = datetime.now(timezone.utc)
    desde = ahora - timedelta(hours=args.horas)
    streams = defaultdict(list)
    total = 0

    for dev in devices:
        host = dev["host"]
        catalogo = events.get(dev.get("class", ""), [])
        if not catalogo:
            continue
        pesos = [e.get("weight", 1) for e in catalogo]
        n = round(float(dev.get("per_hour", 0)) * args.horas)
        for _ in range(n):
            ev = random.choices(catalogo, weights=pesos, k=1)[0]
            cuando = desde + timedelta(
                seconds=random.uniform(0, args.horas * 3600))
            linea = f"{host} | {ev['tag']} {ev['msg'].replace('$HOST', host)}"
            streams[(host, ev.get("severity", "info"))].append(
                (str(int(cuando.timestamp() * 1_000_000_000)), linea))
            total += 1

    envios = 0
    for (host, severidad), valores in streams.items():
        valores.sort(key=lambda v: int(v[0]))
        stream = {
            "job": "syslog",
            "site": args.site,
            "service_name": "syslog",
            "filename": f"/var/log/remote/siembra-{int(ahora.timestamp())}.log",
            "host": host,
            "facility": "local0",
            "severity": severidad,
        }
        for i in range(0, len(valores), 800):
            payload = {"streams": [{"stream": stream,
                                    "values": valores[i:i + 800]}]}
            req = urllib.request.Request(
                f"{args.loki.rstrip('/')}/loki/api/v1/push",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30).read()
            envios += 1

    print(f"sembrado: {total} lineas en {len(streams)} streams "
          f"({envios} envios) para las ultimas {args.horas} h")
    return 0


if __name__ == "__main__":
    sys.exit(main())
