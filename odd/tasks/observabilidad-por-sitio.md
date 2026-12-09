# Observabilidad por sitio — parametrización (T1)

**Objetivo:** extender el contrato de capas a la capa de observabilidad: el
genérico trae los dashboards *site-agnostic*, los generadores y el compose;
cada sitio aporta sus inventarios y dashboards generados bajo `client/`; el
compose monta el set genérico + el set del sitio. Así `revisar_drift.sh`
sigue valiendo (“solo difiere `client/`”) y el merge desde `upstream/main`
no se ensucia.

- **Rama:** `develop` (el release a `main` va con OK explícito).
- **Estrategia de entrega:** commits por unidad de trabajo, con `check_all`
  antes de cada uno.
- **Runner:** `bash scripts/check_all.sh` (lab) + `check_site.sh` (cliente).
- **Alcance:** genérico; sin datos de cliente en este documento ni en el repo.

## Specs

- **S1 — Separación de sets.** `docker/observability/grafana/dashboards/`
  conserva solo los dashboards site-agnostic. Los generados por sitio (Estado
  de la Red, hub/detalles de tráfico, mapas y Geomap) viven en el set del
  sitio: `dashboards-lab/` para el lab y `client/docker/observability/grafana/
  dashboards/` para un cliente.
- **S2 — Generadores parametrizados.** `gen_servicios.py`, `gen_trafico.py` y
  `gen_map.py` aceptan el directorio de entrada (inventario/mapas) y el de
  salida (dashboards); sin argumentos usan los defaults del lab. Todos tienen
  `--check` para el gate. `nav_links.py` y `gen_queries.py` aceptan `--dir`
  (repetible) para normalizar/verificar los dos sets.
- **S3 — Provisioning y compose.** El provisioning de Grafana declara dos
  providers (genérico y sitio), ambos con `foldersFromFilesStructure: true`.
  El compose de observabilidad monta el set genérico y el set del sitio; el
  lab usa `dashboards-lab/` y un cliente lo reemplaza con un override en
  `client/`.
- **S4 — Gates.** `check_all.sh` verifica el lab (genérico + lab, compose,
  generadores, navegación, consultas, tests, dashboards servidos, montajes).
  `check_site.sh` verifica un sitio (deriva, compose con el override,
  generadores del sitio, los dos sets, dashboards servidos).
- **S5 — Sin datos de cliente en el genérico.** Ni nombres, ni IPs, ni hosts
  del sitio en `docker/observability` ni en este documento. El gate de PII del
  repo público lo controla.
- **S6 — El lab sigue funcionando.** Mismos dashboards y navegación que hoy,
  con el set generado movido a `dashboards-lab/`.

## Tasks

- [x] **T1.1 — Separar los sets.** Mover los dashboards generados a
  `dashboards-lab/`; actualizar `provisioning/dashboards/dashboards.yml` (dos
  providers) y los volúmenes de Grafana en `docker-compose.observability.yml`.
  *Check:* `docker compose ... up -d --force-recreate grafana`;
  `/api/folders` sin duplicados; `check_all` con los dashboards servidos.
- [x] **T1.2 — Parametrizar los generadores.** `--salida`, `--inventario`,
  `--mapas`, `--dir`, `--check`; defaults del lab. *Check:*
  `python -m unittest tests.test_observabilidad`; los `gen_* --check`.
- [x] **T1.3 — Gates.** `check_all` sobre los dos sets; `check_site.sh` para el
  cliente; tests de la separación y del compose. *Check:* `check_all` TODO OK.
- [x] **T1.4 — Documentación.** `docs/alta-observabilidad-sitio.md`,
  `docker/observability/README.md`, `MANIFEST.md`; el flujo del repo del
  cliente alineado a `ops/docs/repos-clientes.md`. *Check:* `check_all`; PII.
- [x] **T1.5 — Entrega.** Commit(s) en `develop`; push de `develop`; el release a
  `main` queda a la espera del OK explícito. *Check:* push; `check_all` en el
  commit publicado.

## Log

- **L1 (2026-12-09):** el usuario pidió implementar la capa de observabilidad
  en un sitio real y confirmó el plan, pidiendo tareas documentadas por fase,
  verificaciones antes de avanzar y commits/push cuando corresponda. Se
  omiten los datos del cliente porque este repo es público.
- **L2 (2026-12-09):** aclaración: la parametrización existente cubre stack,
  nginx, mapper y `client/`; **no** cubre la observabilidad. T1 es esa deuda.
  El usuario confirmó el plan y autorizó comenzar por T1.
- **L3 (2026-12-09):** diseño: genérico = dashboards site-agnostic
  (`capacidades`, `tecnico-observabilidad`, `problemas`, `salud-monitoreo`,
  `equipo`); generados = `estado-servicio`, `red-capacidad`, `trafico-*`,
  `mapa-*`, `mapa-geo`. Dos providers de Grafana y dos mounts; el lab usa
  `dashboards-lab/`; el cliente usa `client/docker/observability/grafana/
  dashboards/` vía override.
- **L4 (2026-12-09):** T1.1–T1.4 implementadas y verificadas. `check_all` TODO
  OK: 12 tests, los cinco generadores `--check`, compose válido, dos montajes y
  **17 dashboards servidos**; `/api/folders` da un solo `Cliente` y `Tecnico`
  (sin duplicados). Set genérico en `dashboards/` (5), del lab en
  `dashboards-lab/` (12). Generadores y gates parametrizados. Commit/push de
  `develop`; release a `main` pendiente de OK.
