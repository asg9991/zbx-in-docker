---
name: zbx-ssh-diagnose
description: "Diagnóstico y cambios de DB en Zabbix vía SSH + psql (flujo primario). Usar cuando: investigar incidentes, verificar datos, consultar hosts/items/triggers/problems, tuning, o modificar config en DB. NO usar para dashboards/web (ver zbx-web-modify)."
license: Apache-2.0
metadata:
  author: asg
  version: "1.0"
  scope: project
---

# Zabbix — Diagnóstico vía SSH + DB (Flujo A)

Este es el flujo primario de operación. No desplegar MCP ni APIs para esto.

## Conexión

1. Usar el toolkit ops: `~/projects/ops/bin/work <host>` (levanta VPN ipsec si el cliente lo requiere y luego SSH). Hosts: `zabbix-Sitio-E`, `zabbix-Sitio-A`, `zabbix-Sitio-B`. Lab local: no aplica SSH, operar directo en el host.
2. En el server, entrar a Postgres:
   ```bash
   sudo docker exec -it zabbix-postgres psql -U zabbix -d zabbix
   ```
   O one-shot: `sudo docker exec zabbix-postgres psql -U zabbix -d zabbix -c "SELECT ..."`

## Reglas de oro

- **Read-only por defecto.** SELECT primero. Cualquier UPDATE/DELETE requiere confirmación explícita del usuario antes de ejecutar.
- **Tokens API jamás en archivos, commits ni memoria persistente.** Solo transient en terminal.
- **Backup antes de cualquier cambio gordo** (ver `docs/checklist-servicio.md` §5): `.env.bak` + `pg_dump` fechado.
- **Solo `SELECT` vía ssh+psql** para relevamiento; writes solo con autorización.

## Procedimiento de diagnóstico

1. **Servicio vivo**: seguir `docs/checklist-servicio.md` (cgroup, docker ps, web 200, datos fluyendo, disco, red).
2. **Problemas activos**: query directa a `problem`/`triggers`/`hosts` (ver `docs/checklist-servicio.md` §4).
3. **Freshness de hosts**: `scripts/zbx-host-freshness.sh`, `scripts/zbx-active-agents.sh`.
4. **Tuning**: revisar `docs/instalacion.md` §Tuning y `docs/diagnostico-Sitio-A-20250915.md` (perfil probado Sitio-A: 123 hosts/28k items).
5. **Recuperación**: `docs/recupero.md`.

## Trampas (gotchas) a recordar

- **cgroup, no pgrep**: container y nativo se llaman igual; verificar `/proc/$p/cgroup` para detectar procesos host (ver checklist §1).
- **VPN secuestra subredes Docker** (`172.28.x`): si curl cuelga con VPN activa, agregar `ip rule` por subred del lab.
- **Caché sorda a inserts nuevos**: si un item recién creado no recibe datos en 5 min → `zabbix_server -R config_cache_reload`, si sigue → restart.
- **`name_upper` no se rellena por API**: tras alta nueva, verificar `select hostid from hosts where name_upper='' or name_upper is null;` y corregir con UPDATE.
- **`psql -c` no interpola variables** en este entorno: usar SQL por stdin con dollar-quoting (`$tag$...$tag$`) para textos largos.
- **Mediatype `mediatype.update` vía API necesita Bearer token**; sin token → SQL directo + `config_cache_reload`.
- **Nativo muerto**: `systemctl is-enabled zabbix-server nginx mysql docker` → masked/masked/disabled/enabled.

## Textos largos en DB (dollar-quoting)

```bash
sudo docker exec -i zabbix-postgres psql -U zabbix -d zabbix <<'SQL'
UPDATE media_type SET ... WHERE mediatypeid=97;
SQL
```

Nunca usar `psql -c` con variables `:'var'` para updates de texto largo.

## Docs de referencia (abrir antes de improvisar)

- `docs/checklist-servicio.md` — checklist pre/post servicio
- `docs/diagnostico-Sitio-A-20250915.md` — diagnóstico de incidente real (tuning + red)
- `docs/recupero.md` — recuperación
- `docs/instalacion.md` — instalación y tuning
- `docs/migracion-Sitio-A-config-only.md`, `docs/migracion-Sitio-B-config-only.md` — migración
- `docs/runbook-migracion-Sitio-A.md`, `docs/runbook-migracion-Sitio-B.md` — runbooks
- `docs/telegram-es-i18n.md` — mediatype/Telegram/ES
- `docs/mcp-spike-fase2.md` — MCP lab (solo lectura, no modificar)

## Cuándo NO usar este flujo

- Modificar dashboards o partes web → usar `zbx-web-modify`.
- Consultas read-only simples en lab → MCP lab (`127.0.0.1:8080`, read-only) es aceptable, pero SSH+psql sigue siendo la fuente de verdad.
