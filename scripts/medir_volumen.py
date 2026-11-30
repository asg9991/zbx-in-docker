#!/usr/bin/env python3
"""Mide el volumen real de logs para dimensionar retención y disco.

Uso en un sitio, después de habilitar syslog en los equipos elegidos:

  python3 scripts/medir_volumen.py              # 7 días, tabla por día
  python3 scripts/medir_volumen.py --dias 2     # ventana corta (spike 48 h)
  python3 scripts/medir_volumen.py --factor 5   # compresión supuesta de Loki
  python3 scripts/medir_volumen.py --json       # para el repo del cliente

No inventa el factor de compresión: lo recibe o usa 5 como supuesto explícito.
El tamaño crudo sale de los archivos de rsyslog del sitio.
"""

import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import digest as dg  # noqa: E402


def lineas_del_dia(fin: datetime) -> int:
    """count_over_time de 24 h terminando en `fin` (query instantánea)."""
    q = urllib.parse.quote('sum(count_over_time({job="syslog"}[24h]))')
    url = (f"{dg.GRAFANA}/api/datasources/proxy/uid/loki/loki/api/v1/query"
           f"?query={q}&time={int(fin.timestamp())}")
    req = urllib.request.Request(url, headers=dg._grafana_auth())
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    res = data.get("data", {}).get("result", [])
    return int(float(res[0]["value"][1])) if res else 0


def crudo(dias: int):
    """Bytes y archivos de rsyslog dentro de la ventana (aproximado)."""
    base = Path(dg._env("DATA_DIR") or "/opt/monitoring/data") / "rsyslog"
    if not base.is_dir():
        return None, None
    corte = datetime.now().timestamp() - dias * 86400
    total = n = 0
    for f in base.glob("*.log"):
        if f.stat().st_mtime >= corte:
            total += f.stat().st_size
            n += 1
    return total, n


def main() -> int:
    args = sys.argv[1:]
    dias = 7
    factor = 5.0
    try:
        if "--dias" in args:
            dias = int(args[args.index("--dias") + 1])
        if "--factor" in args:
            factor = float(args[args.index("--factor") + 1])
    except (IndexError, ValueError):
        print("uso: medir_volumen.py [--dias N] [--factor F] [--json]")
        return 2
    if dias < 1:
        print("error: --dias debe ser >= 1")
        return 2
    if factor <= 0:
        print("error: --factor debe ser > 0")
        return 2

    ahora = datetime.now(timezone.utc)
    filas = []
    for i in range(dias):
        fin = ahora - timedelta(days=i)
        filas.append((fin.strftime("%Y-%m-%d"), lineas_del_dia(fin)))
    filas.reverse()

    con_datos = [n for _, n in filas if n > 0]
    promedio = sum(con_datos) / len(con_datos) if con_datos else 0
    bytes_crudo, archivos = crudo(dias)
    bpl = bytes_crudo / promedio if (bytes_crudo and promedio) else 0

    salida = {
        "dias_medidos": len(con_datos),
        "lineas_por_dia": filas,
        "promedio_lineas_dia": round(promedio),
        "bytes_linea_crudo": round(bpl, 1),
        "factor_compresion_supuesto": factor,
        "proyeccion": {
            f"{d}d": {
                "lineas": round(promedio * d),
                "crudo_mb": round(promedio * d * bpl / 1e6, 1) if bpl else None,
                "loki_mb": round(promedio * d * bpl / factor / 1e6, 1) if bpl else None,
            }
            for d in (7, 30, 90)
        },
        "archivos_rsyslog": archivos,
    }

    if "--json" in args:
        print(json.dumps(salida, indent=2, ensure_ascii=False))
        return 0

    print(f"# Volumen de logs — {len(con_datos)} día(s) con datos\n")
    for dia, n in filas:
        print(f"  {dia}  {n:>10,} líneas")
    print(f"\n  promedio: {promedio:,.0f} líneas/día")
    if bpl:
        print(f"  crudo rsyslog: {bpl:.1f} B/línea ({archivos} archivo/s)")
        print(f"\n  proyección (factor {factor:g} supuesto):")
        for k, v in salida["proyeccion"].items():
            print(f"    {k:>3}  {v['lineas']:>12,} líneas  "
                  f"crudo {v['crudo_mb']:>7} MB  loki ~{v['loki_mb']:>7} MB")
        print("\n  Ajustar LOKI_RETENTION y los topes de ingesta con estos números.")
    else:
        print("  sin archivos crudos en la ventana: medir solo con Loki")
    return 0


if __name__ == "__main__":
    sys.exit(main())
