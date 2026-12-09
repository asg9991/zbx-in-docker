#!/usr/bin/env bash
# Gate de un checkout de cliente: deriva + compose del sitio + set del sitio.
# Lo invoca check_all.sh cuando existe client/ (ver docs/alta-observabilidad-sitio.md).
#
# Convención del set del sitio:
#   client/servicios.yml
#   client/docker/observability/trafico/<sitio>.yml
#   client/docker/observability/maps/<sitio>.yml
#   client/docker/observability/grafana/dashboards/   (generados)
#   client/docker/docker-compose.obs-<sitio>.yml      (montaje en Grafana)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
fail=0

ok()   { printf "  ok   %s\n" "$1"; }
bad()  { printf "  FALLA %s\n" "$1"; fail=1; }

SITE_DIR="${OBS_SITE_DIR:-client/docker/observability}"
DASH="$SITE_DIR/grafana/dashboards"
SERVICIOS="${OBS_SERVICIOS:-client/servicios.yml}"

echo "== deriva"
bash scripts/revisar_drift.sh >/tmp/check_site_drift.txt 2>&1
case $? in
  0) ok "$(grep -m1 'commits detrás' /tmp/check_site_drift.txt | sed 's/^ *//')" ;;
  1) bad "deriva fuera de client/ (ver scripts/revisar_drift.sh)" ;;
  2) ok "sin upstream configurado: deriva no verificada" ;;
esac

echo "== compose"
FILES=(-f docker-compose.yml -f docker-compose.observability.yml)
[ -f ../client/docker/docker-compose.cf-flexible.yml ] && \
  FILES+=(-f ../client/docker/docker-compose.cf-flexible.yml)
for f in ../client/docker/docker-compose.obs-*.yml; do
  [ -f "$f" ] && FILES+=(-f "$f")
done
if (cd docker && docker compose "${FILES[@]}" --profile observability config --quiet 2>/dev/null); then
  ok "config válido"
else
  bad "config inválido"
fi

echo "== generadores del sitio"
python3 scripts/gen_servicios.py "$SERVICIOS" --resolve --check --salida "$DASH" >/dev/null 2>&1 \
  && ok "estado de la red" || bad "estado de la red (gen_servicios.py)"
python3 scripts/gen_trafico.py --check --inventario "$SITE_DIR/trafico" --salida "$DASH" >/dev/null 2>&1 \
  && ok "tráfico" || bad "tráfico (gen_trafico.py)"
python3 scripts/gen_map.py --resolve --check --mapas "$SITE_DIR/maps" --salida "$DASH" >/dev/null 2>&1 \
  && ok "mapas" || bad "mapas (gen_map.py)"
python3 scripts/nav_links.py --check --dir docker/observability/grafana/dashboards --dir "$DASH" >/dev/null 2>&1 \
  && ok "navegación" || bad "navegación"
python3 scripts/gen_queries.py --check --dir docker/observability/grafana/dashboards --dir "$DASH" >/dev/null 2>&1 \
  && ok "consultas" || bad "consultas"

echo "== pruebas estáticas"
if python3 -m unittest tests.test_observabilidad >/tmp/check_site_tests.txt 2>&1; then
  ok "$(grep -oE 'Ran [0-9]+ tests?' /tmp/check_site_tests.txt) (tests/test_observabilidad.py)"
else
  bad "pruebas estáticas (ver python3 -m unittest tests.test_observabilidad -v)"
fi

echo "== dashboards servidos (genérico + sitio)"
if command -v curl >/dev/null; then
  PAIRS=$(python3 - <<'PY_UIDS'
import json, pathlib
for base in ("docker/observability/grafana/dashboards",
             "client/docker/observability/grafana/dashboards"):
    for f in sorted(pathlib.Path(base).rglob("*.json")):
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
