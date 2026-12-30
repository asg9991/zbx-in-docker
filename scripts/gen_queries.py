#!/usr/bin/env python3
"""Inyecta las consultas canonicas en los dashboards provisionados.

Cada target de Infinity lleva `"query": "<nombre>"`; este script reemplaza su
body/root_selector/columnas por la definicion de scripts/observability/queries.py.
Asi el API se cambia en un solo archivo.

Uso: python3 scripts/gen_queries.py [--dir <dir>]... [--check]

Sin --dir usa el set generico y el del lab. Un sitio pasa su propio dir.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "observability"))
import queries  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DASH_DEFAULT = [
    ROOT / "docker/observability/grafana/dashboards",
    ROOT / "docker/observability/grafana/dashboards-site",
]


def _dirs(argv):
    dirs = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--dir":
            dirs.append(Path(argv[i + 1]))
            i += 2
            continue
        if a.startswith("--dir="):
            dirs.append(Path(a.split("=", 1)[1]))
            i += 1
            continue
        i += 1
    return dirs or DASH_DEFAULT


def iter_targets(panels):
    for pan in panels:
        for t in pan.get("targets", []):
            yield t
        yield from iter_targets(pan.get("panels", []))


def main() -> int:
    check = "--check" in sys.argv
    cambios = 0
    for base in _dirs(sys.argv[1:]):
        for path in sorted(base.rglob("*.json")):
            dash = json.loads(path.read_text())
            tocado = False
            for t in iter_targets(dash.get("panels", [])):
                nombre = t.get("query")
                if not nombre or t.get("source") == "inline":
                    continue
                if nombre not in queries.QUERIES:
                    print(f"ERROR {path.name}: consulta desconocida '{nombre}'")
                    return 1
                nuevo = queries.target(nombre, t.get("refId", "A"))
                nuevo["query"] = nombre
                if t != nuevo:
                    if not check:
                        t.clear()
                        t.update(nuevo)
                    tocado = True
                    cambios += 1
            if tocado and not check:
                path.write_text(json.dumps(dash, indent=2, ensure_ascii=False) + "\n")
                print(f"actualizado: {path.relative_to(ROOT)}")
    if check and cambios:
        print(f"{cambios} target(s) desactualizados")
        return 1
    print(f"{'ok' if check else 'listo'}: {cambios} target(s) {'verificados' if check else 'regenerados'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
