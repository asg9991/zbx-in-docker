# Observabilidad híbrida (Loki + Grafana + Alloy)

Implementación de la capa de observabilidad descrita en el
[ADR 0001](../../docs/adr/0001-observabilidad-hibrida-loki-grafana.md):
receptor syslog, Alloy, Loki y Grafana provisionada con datasources y
dashboards genéricos.

- Alta en un sitio (recursos, firewall, syslog, verificación y medición):
  [`docs/alta-observabilidad-sitio.md`](../../docs/alta-observabilidad-sitio.md).
- Dashboards genéricos: `grafana/dashboards/`; el set del sitio se monta en
  `/var/lib/grafana/dashboards-site` con un override de `client/`.
- Verificación genérica: `bash scripts/check_all.sh`; en un sitio,
  `bash scripts/check_site.sh`.
