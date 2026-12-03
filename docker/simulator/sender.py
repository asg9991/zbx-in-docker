#!/usr/bin/env python3
"""lab-simulator: alimenta el lab por dos caminos.

1. Items trapper de Zabbix (metricas): cada metrica es una funcion pura del
   reloj (baseline + ventanas de incidente ciclicas), determinista y sin
   estado.
2. Syslog a rsyslog (logs): eventos por clase de equipo, con severidad real y
   una siembra historica de N dias para que los dashboards tengan tendencia.

Los dos caminos son independientes: las ventanas de incidente son por metrica
y los logs se eligen por peso. No hay correlacion garantizada metrica-log.

Configuracion: docker/simulator/scenarios.yml (montado read-only).
"""

import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

import yaml

SCENARIOS_FILE = os.getenv("LAB_SCENARIOS", "/etc/lab-sim/scenarios.yml")
TRAFFIC_FILE = os.getenv("LAB_TRAFFIC", "/etc/lab-sim/trafico.yml")
SERVER = os.getenv("ZABBIX_SERVER", "zabbix-server")
PORT = os.getenv("ZABBIX_TRAPPER_PORT", "10051")
SYSLOG_HOST = os.getenv("SYSLOG_HOST", "rsyslog")
SYSLOG_PORT = int(os.getenv("SYSLOG_PORT", "1514"))

# facility local0 (16) * 8 + severidad syslog
SEVERITY_PRI = {"emerg": 0, "alert": 1, "crit": 2, "err": 3,
                "warning": 4, "notice": 5, "info": 6, "debug": 7}


def send(host: str, key: str, value) -> None:
    """Envia un valor al trapper y loguea el resultado de una linea."""
    result = subprocess.run(
        ["zabbix_sender", "-z", SERVER, "-p", PORT, "-s", host, "-k", key,
         "-o", str(value)],
        capture_output=True, text=True)
    output = (result.stdout.strip().splitlines() or [result.stderr.strip()])[-1]
    stamp = time.strftime("%H:%M:%S")
    print(f"[{stamp}] {host} {key}={value} :: {output}", flush=True)


def send_batch(items) -> None:
    """Envia muchos valores en una sola invocacion de zabbix_sender.

    Con una interfaz por boca el volumen crece (32 enlaces x 3-4 items): un
    proceso por valor serian ~110 procesos cada 10 s. `-i` manda todo junto.
    """
    if not items:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
        for host, key, value in items:
            fh.write(f"{host} {key} {value}\n")
        path = fh.name
    try:
        result = subprocess.run(
            ["zabbix_sender", "-z", SERVER, "-p", PORT, "-i", path],
            capture_output=True, text=True)
        if result.returncode != 0:
            stamp = time.strftime("%H:%M:%S")
            print(f"[{stamp}] sender ERROR: {result.stdout.strip()} "
                  f"{result.stderr.strip()}", flush=True)
    finally:
        os.unlink(path)


def descubrir(host: str, key: str, macros: str, valores) -> None:
    """Manda la lista de recursos de un LLD: {data:[{<macro>: valor}, ...]}."""
    send(host, key, json.dumps({"data": [{macros: v} for v in valores]}))


def in_window(now: float, incident: dict) -> bool:
    """True si 'now' cae dentro de la ventana ciclica del incidente."""
    return (now % incident["every"]) < incident["duration"]


class Metric:
    """Un item trapper con baseline, jitter, rampas e incidentes."""

    def __init__(self, host: str, spec: dict, t0: float):
        self.host = host
        self.key = spec["key"]
        self.baseline = float(spec.get("baseline", 0))
        self.jitter = float(spec.get("jitter", 0))
        self.incidents = spec.get("incidents", [])
        self.ramp = spec.get("ramp")
        self.integer = bool(spec.get("integer")) or self.key.endswith(".status")
        self.t0 = t0

    def value_at(self, now: float):
        value = self.baseline

        if self.ramp:
            span = self.ramp["minutes"] * 60
            target = float(self.ramp["target"])
            rate = (target - self.baseline) / span
            # Vale para rampas que suben y que bajan (target < baseline): el valor
            # queda acotado entre baseline y target, no siempre por arriba.
            lo, hi = min(self.baseline, target), max(self.baseline, target)
            value = min(hi, max(lo, self.baseline + (now - self.t0) * rate))

        for incident in self.incidents:
            if in_window(now, incident):
                value = float(incident["value"])
                break

        if self.jitter and value == self.baseline:
            value += random.uniform(-self.jitter, self.jitter)

        if value < 0:
            value = 0

        return int(round(value)) if self.integer else round(value, 2)


class Interface:
    """Un enlace del inventario de red (una boca, radio o PON).

    Emite in/out/utilizacion (y errores, en cero si la boca no los declara).
    Los radios WiFi emiten clientes + throughput por banda; los PON agregan
    ONUs online. El mismo inventario alimenta `gen_trafico.py`: panel y dato
    no se pueden desincronizar.
    """

    def __init__(self, host: str, spec: dict, t0: float):
        self.host = host
        self.ifname = str(spec["ifname"])
        self.role = spec.get("role", "access")
        self.capacity = float(spec.get("capacity", 1000))
        self.in_base = float(spec.get("baseline_in", 0))
        self.out_base = float(spec.get("baseline_out", 0))
        self.saturation = spec.get("saturation")
        self.errors = bool(spec.get("errors"))
        self.band = spec.get("band")
        self.clients = spec.get("clients")
        self.onus = spec.get("onus")
        self.t0 = t0

    def _direccion(self, base: float, now: float) -> float:
        value = base * random.uniform(0.9, 1.1) if base else 0.0
        if self.saturation and in_window(now, self.saturation):
            value = base * float(self.saturation.get("factor", 2)) \
                * random.uniform(0.95, 1.05)
        return min(value, self.capacity * 0.98)

    def values(self, now: float):
        if self.role == "wifi":
            clientes = int(round((self.clients or 0) * random.uniform(0.85, 1.15)))
            return [
                (f"lab.wifi.clients[{self.band}]", max(0, clientes)),
                (f"lab.wifi.throughput[{self.band}]",
                 round(self._direccion(self.in_base, now), 2)),
            ]

        entrada = self._direccion(self.in_base, now)
        salida = self._direccion(self.out_base, now)
        util = round(min(99.9, entrada / self.capacity * 100), 1) \
            if self.capacity else 0.0
        valores = [
            (f"lab.net.if.in[{self.ifname}]", round(entrada, 2)),
            (f"lab.net.if.out[{self.ifname}]", round(salida, 2)),
            (f"lab.net.if.util[{self.ifname}]", util),
        ]
        burst = bool(self.saturation) and in_window(now, self.saturation)
        if self.role == "pon" and self.onus is not None:
            onus = int(self.onus) - (1 if burst else 0)
            valores.append((f"lab.pon.onu.online[{self.ifname}]", max(0, onus)))
        errores = random.randint(20, 80) if (self.errors and burst) else 0
        valores.append((f"lab.net.if.errors[{self.ifname}]", errores))
        return valores


class SyslogSim:
    """Genera syslog por clase de equipo y lo manda al receptor."""

    def __init__(self, config: dict):
        self.devices = config.get("devices", [])
        self.events = config.get("events", {})
        self.backfill_days = int(os.getenv(
            "LAB_BACKFILL_DAYS", config.get("backfill_days", 0)))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sent = 0

    def _line(self, when: datetime, host: str, event: dict) -> bytes:
        pri = 16 * 8 + SEVERITY_PRI.get(event.get("severity", "info"), 6)
        # RFC5424 con zona explicita (Z). Con RFC3164 el receptor interpreta
        # la hora en SU zona y, si el emisor esta en UTC, el mensaje queda
        # 3 h en el futuro y Loki lo rechaza ("timestamp too new").
        stamp = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
        tag = event["tag"]
        msg = event["msg"].replace("$HOST", host)
        # RFC5424: PRI VERSION TS HOST APP-NAME PROCID MSGID STRUCTURED-DATA MSG.
        # Sin el campo STRUCTURED-DATA el receptor no parsea el formato real
        # que mandan los equipos, y la demo no probaria lo que hay en el sitio.
        return f"<{pri}>1 {stamp}Z {host} {tag} - - - {msg}\n".encode()

    def _emit(self, when: datetime, host: str, cls: str, count: int) -> None:
        catalog = self.events.get(cls, [])
        if not catalog:
            return
        weights = [e.get("weight", 1) for e in catalog]
        for _ in range(count):
            event = random.choices(catalog, weights=weights, k=1)[0]
            try:
                self.sock.sendto(self._line(when, host, event),
                                 (SYSLOG_HOST, SYSLOG_PORT))
                self.sent += 1
            except OSError:
                return

    def run_backfill(self) -> None:
        """Siembra historica: N dias completos hacia atras, repartido por hora.

        Cada dia se ubica en su propia ventana de 24 h terminando en `now`
        (day=1 va de now-24h a now), no en el dia calendario anterior: asi la
        vista de 24 h del lab queda cubierta de punta a punta.

        Requiere que Loki no tenga ya datos vivos para esos streams: Loki
        rechaza entradas viejas insertadas despues de una mas nueva
        ("entry too far behind"). Por eso la siembra se corre al levantar un
        Loki vacio (LAB_BACKFILL_DAYS=... en el primer arranque).
        """
        if self.backfill_days <= 0:
            return
        now = datetime.now()
        total = 0
        for day in range(self.backfill_days, 0, -1):
            for device in self.devices:
                per_hour = float(device.get("per_hour", 0))
                # Menos volumen cuanto mas atras, para que se vea natural.
                factor = 1.0 if day <= 2 else 0.6
                inicio = now - timedelta(days=day)
                for hour in range(24):
                    n = int(round(per_hour * factor))
                    if n <= 0:
                        continue
                    when = inicio + timedelta(
                        hours=hour, minutes=random.randint(0, 59),
                        seconds=random.randint(0, 59))
                    self._emit(when, device["host"], device.get("class", ""), n)
                    total += n
        print(f"syslog backfill: {total} lineas en {self.backfill_days} dias "
              f"({self.sent} enviadas)", flush=True)

    def tick(self, interval: float) -> None:
        for device in self.devices:
            rate = float(device.get("per_hour", 0)) / 3600.0 * interval
            n = int(rate)
            if random.random() < (rate - n):
                n += 1
            if n:
                self._emit(datetime.now(), device["host"],
                           device.get("class", ""), n)


def main() -> int:
    try:
        with open(SCENARIOS_FILE, encoding="utf-8") as handle:
            config = yaml.safe_load(handle)
    except FileNotFoundError:
        print(f"ERROR: no encuentro {SCENARIOS_FILE}", file=sys.stderr)
        return 1

    interval = int(config.get("interval", 10))
    devices = config.get("devices", {})
    t0 = time.time()

    metrics = []
    for host, device in devices.items():
        for spec in device.get("metrics", []):
            metrics.append(Metric(host, spec, t0))

    # Interfaces de red: el inventario es la misma fuente que usa el generador
    # del dashboard (docker/observability/trafico/<slug>.yml).
    try:
        with open(TRAFFIC_FILE, encoding="utf-8") as handle:
            inventario = yaml.safe_load(handle) or {}
    except FileNotFoundError:
        inventario = {}
        print(f"AVISO: no encuentro {TRAFFIC_FILE}; sin trafico por interfaz",
              flush=True)

    interfaces = []
    for dev in inventario.get("devices", []):
        for spec in dev.get("interfaces", []):
            interfaces.append(Interface(dev["host"], spec, t0))

    def publicar_descubrimientos() -> None:
        """Manda un LLD por host: interfaces, radios y PONs."""
        por_host = {}
        for it in interfaces:
            d = por_host.setdefault(it.host, {"if": [], "wifi": [], "pon": []})
            if it.role == "wifi":
                d["wifi"].append(it.band)
            else:
                d["if"].append(it.ifname)
            if it.role == "pon":
                d["pon"].append(it.ifname)
        for host, d in por_host.items():
            if d["if"]:
                descubrir(host, "lab.if.discovery", "{#IFNAME}", d["if"])
            if d["wifi"]:
                descubrir(host, "lab.wifi.discovery", "{#BANDA}", d["wifi"])
            if d["pon"]:
                descubrir(host, "lab.pon.discovery", "{#PON}", d["pon"])

    syslog_cfg = config.get("syslog", {})
    sim = SyslogSim(syslog_cfg)

    print(f"lab-simulator arriba: {len(metrics)} metricas, "
          f"{len(interfaces)} interfaces, "
          f"{len(syslog_cfg.get('devices', []))} equipos con syslog, "
          f"intervalo {interval}s", flush=True)

    sim.run_backfill()

    if os.getenv("LAB_BACKFILL_ONLY") == "1":
        print("backfill-only: saliendo", flush=True)
        return 0

    ultimo_descubrimiento = 0.0
    while True:
        started = time.time()
        # Cada 10 min: si la DB de Zabbix se reimporto, los prototipos vuelven
        # a crear los items sin reiniciar el simulador.
        if started - ultimo_descubrimiento > 600:
            publicar_descubrimientos()
            ultimo_descubrimiento = started
        items = [(m.host, m.key, m.value_at(started)) for m in metrics]
        for it in interfaces:
            items.extend((it.host, k, v) for k, v in it.values(started))
        send_batch(items)
        sim.tick(max(1.0, interval))
        elapsed = time.time() - started
        time.sleep(max(1.0, interval - elapsed))


if __name__ == "__main__":
    sys.exit(main())
