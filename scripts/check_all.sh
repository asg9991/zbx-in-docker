#!/usr/bin/env bash
# Verificación de coherencia de la capa de observabilidad.
# Corre en ~20 s y es lo que debería ejecutarse antes de cada commit/deploy.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
fail=0

ok()   { printf "  ok   %s\n" "$1"; }
bad()  { printf "  FALLA %s\n" "$1"; fail=1; }

echo "== higiene del checkout"
if [ -d client ]; then
  # Checkout de cliente: lo único que puede diferir del genérico es client/.
  bash scripts/revisar_drift.sh >/tmp/check_drift.txt 2>&1
  case $? in
    0) ok "$(grep -m1 'commits detrás' /tmp/check_drift.txt | sed 's/^ *//')" ;;
    1) bad "deriva fuera de client/ (ver scripts/revisar_drift.sh)" ;;
    2) ok "sin upstream configurado: deriva no verificada" ;;
  esac
else
  # Repo público: el historial no debe contener datos de cliente.
  if python3 scripts/auditar_pii_repo.py >/tmp/check_pii.txt 2>&1; then
    ok "sin datos de cliente en el historial"
  else
    bad "datos de cliente en el historial (ver scripts/auditar_pii_repo.py)"
  fi
fi

echo "== compose"
if (cd docker && docker compose -f docker-compose.yml -f docker-compose.lab.yml \
     -f docker-compose.observability.yml --profile lab --profile observability \
     config --quiet 2>/dev/null); then ok "config válido"; else bad "config inválido"; fi

echo "== generadores sincronizados"
python3 scripts/gen_queries.py --check >/dev/null 2>&1 && ok "consultas" || bad "consultas desincronizadas"
python3 scripts/nav_links.py --check >/dev/null 2>&1 && ok "navegación" || bad "navegación inconsistente"
python3 scripts/gen_trafico.py --check >/dev/null 2>&1 && ok "dashboard de tráfico" || bad "dashboard de tráfico desactualizado (gen_trafico.py)"

echo "== límites de memoria"
if (cd docker && docker compose -f docker-compose.yml -f docker-compose.lab.yml \
     -f docker-compose.observability.yml --profile lab --profile observability \
     config --format json 2>/dev/null) | python3 -c '
import json, sys
svc = json.load(sys.stdin)["services"]
faltan = [n for n in ("rsyslog", "rsyslog-retention", "loki", "alloy", "grafana")
          if not svc.get(n, {}).get("mem_limit")]
sys.exit(1 if faltan else 0)'; then
  ok "todos los servicios de observabilidad tienen mem_limit"
else
  bad "algún servicio de observabilidad sin mem_limit (protege a Zabbix de un pico)"
fi

echo "== higiene de dashboards"
# Los dashboards de cliente no llevan valores de sitio (ni variables): el grupo
# se resuelve con /.*/ (todos los grupos del Zabbix del sitio). Así el genérico
# sirve tal cual en lab y en cualquier cliente. Ver docs/alta-observabilidad-sitio.md
# Falla cerrado: si el directorio no existe o no se puede leer, es FALLA.
if python3 - <<'PY_HIG'
import pathlib, re, sys
d = pathlib.Path("docker/observability/grafana/dashboards/Cliente")
if not d.is_dir():
    sys.exit(2)
prohibido = re.compile(r"\$grupo|Lab/Simulados|172\.28\.")
for f in sorted(d.glob("*.json")):
    if prohibido.search(f.read_text()):
        print(f.name)
        sys.exit(1)
PY_HIG
then
  ok "sin valores de sitio en dashboards de cliente"
else
  bad "dashboards de cliente con valores de sitio o variables (usar group /.*/)"
fi

echo "== pruebas estáticas"
if python3 -m unittest tests.test_observabilidad >/tmp/check_tests.txt 2>&1; then
  ok "$(grep -oE 'Ran [0-9]+ tests?' /tmp/check_tests.txt) (tests/test_observabilidad.py)"
else
  bad "pruebas estáticas (ver python3 -m unittest tests.test_observabilidad -v)"
fi

echo "== mapper de VLANs"
if python3 scripts/test_vlan_mapper.py >/tmp/check_mapper.txt 2>&1; then
  ok "$(grep -oE 'Ran [0-9]+ tests?' /tmp/check_mapper.txt) (test_vlan_mapper.py)"
else
  bad "mapper (ver python3 scripts/test_vlan_mapper.py)"
fi

echo "== contexto"
python3 scripts/digest.py --check >/dev/null 2>&1 && ok "clases + servicios" || bad "contexto inválido"

echo "== clasificador"
if python3 scripts/evaluar_clasificador.py >/tmp/check_clasificador.txt 2>&1; then
  ok "$(grep -m1 RETENCIÓN /tmp/check_clasificador.txt | sed 's/^ *//')"
else
  bad "precisión bajo el umbral (ver scripts/evaluar_clasificador.py)"
fi

echo "== disco"
bash scripts/check_disk.sh >/dev/null 2>&1 && ok "espacio suficiente" || bad "poco espacio libre (scripts/check_disk.sh)"

echo "== montaje de dashboards (grafana)"
# Un bind mount de directorio no sigue un reemplazo de inodo (git checkout,
# restore, borrar y recrear): Grafana queda viendo un directorio vacio y la
# provision falla en silencio. Comparar dev:inodo del host y del contenedor
# detecta el caso antes de mirar los dashboards.
DASH_HOST="docker/observability/grafana/dashboards"
if command -v docker >/dev/null 2>&1 && docker inspect zbx-grafana >/dev/null 2>&1; then
  HOST_ID=$(stat -c '%d:%i' "$DASH_HOST" 2>/dev/null || true)
  CONT_ID=$(docker exec zbx-grafana stat -c '%d:%i' /var/lib/grafana/dashboards 2>/dev/null || true)
  if [ -z "$CONT_ID" ]; then
    bad "no se pudo leer /var/lib/grafana/dashboards dentro de Grafana"
  elif [ "$HOST_ID" != "$CONT_ID" ]; then
    bad "bind mount viejo (host $HOST_ID != contenedor $CONT_ID): recrear con 'up -d --force-recreate grafana'"
  else
    ok "Grafana ve el directorio actual"
  fi
else
  ok "Grafana no desplegado: sin verificar"
fi

echo "== dashboards servidos"
if command -v curl >/dev/null; then
  # UIDs y titulos esperados desde los dashboards presentes: sirve en lab y
  # en un cliente, sin listas hardcodeadas que se desactualizan.
  PAIRS=$(python3 - <<'PY_UIDS'
import json, pathlib
for f in sorted(pathlib.Path("docker/observability/grafana/dashboards").rglob("*.json")):
    d = json.loads(f.read_text())
    if d.get("uid"):
        print(f"{d['uid']}\t{d.get('title', '')}")
PY_UIDS
)
  [ -n "$PAIRS" ] || bad "no se pudieron listar los dashboards"
  GHOST="${GRAFANA_ROOT_URL:-$(grep -m1 '^GRAFANA_ROOT_URL=' docker/.env 2>/dev/null | cut -d= -f2)}"
  GHOST="${GHOST:-http://127.0.0.1/grafana/}"
  GBASE="${GHOST%/}"
  T=$(grep -m1 '^GF_READ_TOKEN=' docker/.env 2>/dev/null | cut -d= -f2 || true)
  if [ -n "$T" ]; then
    AUTH=(-H "Authorization: Bearer $T")
  else
    U=$(grep -m1 '^GF_ADMIN_USER=' docker/.env 2>/dev/null | cut -d= -f2)
    P=$(grep -m1 '^GF_ADMIN_PASSWORD=' docker/.env 2>/dev/null | cut -d= -f2)
    B=$(printf '%s:%s' "$U" "$P" | base64 -w0)
    AUTH=(-H "Authorization: Basic $B")
  fi
  # La API (no la SPA /d/<uid>, que devuelve 200 aunque el dashboard no
  # exista) valida que el dashboard este provisionado y con el titulo actual.
  GFJSON=$(mktemp)
  while IFS=$'\t' read -r uid title; do
    code=$(curl -s -o "$GFJSON" -w '%{http_code}' "${AUTH[@]}" "$GBASE/api/dashboards/uid/$uid")
    if [ "$code" != "200" ]; then
      bad "$uid ($code)"
      continue
    fi
    got=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("dashboard",{}).get("title",""))' "$GFJSON")
    [ "$got" = "$title" ] && ok "$uid" || bad "$uid: titulo '$got' (esperado '$title')"
  done <<< "$PAIRS"
  rm -f "$GFJSON"
fi

echo
[ "$fail" = "0" ] && echo "TODO OK" || echo "HAY FALLAS"
exit "$fail"
