#!/usr/bin/env bash
# Gate de deriva para un checkout de cliente.
#
# El modelo (ops/docs/repos-clientes.md) dice: el repo del cliente es el
# genérico + `client/`. Todo lo demás llega por merge desde `upstream/main`.
# Si un checkout diverge del genérico en algo fuera de `client/`, esa
# particularidad debía estar parametrizada: se corrige en el genérico y se
# vuelve a mergear.
#
#   bash scripts/revisar_drift.sh              # usa upstream/main
#   bash scripts/revisar_drift.sh origin/main  # otra referencia
#
# Sale 0 si solo difiere client/ (y .env no está versionado), 1 si hay deriva.
set -uo pipefail

UP="${1:-upstream/main}"
if ! git rev-parse --verify "$UP" >/dev/null 2>&1; then
  echo "falta '$UP': correr 'git fetch upstream' primero"
  exit 2
fi

fuera=()
while IFS= read -r f; do
  [ -n "$f" ] && fuera+=("$f")
done < <(git diff --name-only "$UP...HEAD" | grep -vE '^client/' || true)

atras=$(git rev-list --count "HEAD..$UP" 2>/dev/null || echo 0)
adelante=$(git rev-list --count "$UP..HEAD" 2>/dev/null || echo 0)

echo "== deriva contra $UP"
echo "  commits detrás del genérico: $atras"
echo "  commits propios (esperado: solo client/): $adelante"

if [ "${#fuera[@]}" -eq 0 ]; then
  echo "  ok: solo difiere client/"
  exit 0
fi

echo "  FALLA: ${#fuera[@]} archivo(s) fuera de client/:"
printf '    %s\n' "${fuera[@]}" | head -20
echo
echo "  Regla: si el conflicto o la diferencia es en un archivo genérico,"
echo "  la particularidad debía estar parametrizada (config, .env, client/)."
echo "  Corregir el genérico primero y volver a mergear."
exit 1
