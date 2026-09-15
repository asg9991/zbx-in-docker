# Diagnóstico Sitio-A — Alarmas APs post-migración a Docker (2025-09-15)

## Resumen ejecutivo

Tras migrar Zabbix nativo → dockerizado (`zbx-in-docker` 7.4.13) en `zabbix-Sitio-A` (190.92.103.252) se dispararon alarmas de APs con notificaciones Telegram. La investigación read-only (sin reinicios previos al tuneo) encontró **dos causas superpuestas**: sub-provisioning del server en Docker (defaults) + **partición real de red 10.0.0.16/16** detrás de `10.0.0.10`.

El tuneo del server ya fue aplicado y validado; la incidencia de red persiste y requiere revisión del lado cliente.

---

## 1. Tuning Zabbix Server Docker

### Antes (defaults imagen oficial)
- Ninguna variable `ZBX_*` en `docker/.env` → `StartPingers=1`, `StartPollers=5`, `StartSNMPPollers=1`, `CacheSize=32M`.
- Nativo previo: `StartPingers=400`, `CacheSize=2G`, `TrendCacheSize=1G`, `ValueCacheSize=2G`, `Timeout=4` (`/etc/zabbix/zabbix_server.conf`).

### Síntomas observados pre-tuneo
- `snmp poller #1 [got 130 values, queued 131 in 5 sec, awaiting 34]` saturado 24/7.
- `preprocessing manager [queued 174]` y creciendo.
- `zabbix_server.log` decenas de eventos/min:
  ```
  SNMP agent item "net.if.*" on host "ap-base-2xx" failed: first/another network error, wait 15 sec
  temporarily disabling SNMP agent checks on host "ap-base-2xx": interface unavailable
  enabling SNMP agent checks on host "ap-base-2xx": interface became available
  ```

### Después (aplicado 2025-09-15 18:20 AR, `docker/.env` + `docker compose up -d`)
```ini
ZBX_STARTPOLLERS=30
ZBX_STARTSNMPPOLLERS=25
ZBX_STARTPINGERS=20
ZBX_STARTPOLLERSUNREACHABLE=5
ZBX_STARTTRAPPERS=10
ZBX_STARTPREPROCESSORS=16
ZBX_STARTDBSYNCERS=8
ZBX_CACHESIZE=2G
ZBX_HISTORYCACHESIZE=512M
ZBX_TRENDCACHESIZE=1G
ZBX_VALUECACHESIZE=2G
ZBX_TIMEOUT=4
```
- Verificado `ps aux`: 20 pingers, 25 snmp pollers, 30 pollers, env efectivo ok.
- Logs 2 min post-tuneo: **1 único** `temporarily disabling` vs 40+ previos (-95%).
- `docker stats`: server 172 MiB / 15% CPU, postgres 195 MiB — holgado en host 8c/62 GiB.

### Salvedad — ajustar según producción

> ⚠️ **Estos valores son un perfil base probado en Sitio-A (123 hosts / 28.968 items / 32 APs, 8 cores, 62 GiB). Cada instalación DEBE tunear según su escala.** Más hosts, más items SNMP/ICMP, más preprocessing o Housekeeper requieren más pollers/pingers y caches. Si venís de un Zabbix nativo, replicá `StartPingers`, `CacheSize`, `ValueCacheSize` de tu `zabbix_server.conf` previo; **no dejes los defaults de Docker** (5/1/32M) porque generan falsos positivos idénticos. Ver `docs/instalacion.md` § Tuning.

---

## 2. Incidencia de red 10.0.0.16/16

### Evidencia desde zabbix-Sitio-A (read-only, sin tocar red)
- **Local 10.0.0.41/24 (eno2, 10.0.0.53):** `ping 10.0.0.44/.13` 10/10 OK 1.1 ms desde host **y** desde `docker exec zabbix-server ping` → descarta cuello Docker en ICMP.
- **Remoto 10.0.0.16/16 via 10.0.0.10 (eno1, 10.0.0.4):**
  ```
  ip route: 10.0.0.16/16 via 10.0.0.10 dev eno1
  ping 10.0.0.10 → OK 0.4 ms (host y container)
  ping 10.0.0.17 → OK 25 ms
  ping 10.0.0.19/.213/.214/.215/.226/.230/.242/.245 → 100% loss (host y container, fping y ping coinciden)
  ```
  Zabbix llega al gateway pero el gateway no entrega a los APs.

### Inventario afectado (DB Zabbix, `hstgrp.name = AP`)
- 32 APs totales. Afectados 10.1.0.x: `ap-base-212 (10.0.0.19)`, `213`, `214`, `215`, `217`, `226`, `227`, `228`, `230`, `237`, `242`, `245`, `246`, `247`, `248`, `249`, `ap-base-ptp-laluisa (10.0.0.18)`.
- No afectados 192.168.10.x: `ap-base-11 (.11)`, `13`, `14`, `17`, `18`, `21`, `22`, `6`, `arrebeef (.123)`, `vina (.106)`, etc. (19 hosts).
- Items: 3× `icmpping/icmppingloss/icmppingsec` cada 1m por host; trigger flapping observado es real (no solo timeout Zabbix).

### Qué necesita el cliente revisar en 10.0.0.10
Equipo `10.0.0.10` (MAC 42:63:ed:09:dd:58, REACHABLE en ARP) — presumiblemente Mikrotik/Router que enruta `10.0.0.16/16`. Sugerimos validar:
- `ip route / bridge vlan / interface` — ¿sigue vigente la ruta/VLAN `10.0.0.16/16`?
- `ip arp / firewall` — ¿ARP de `10.0.0.19` aparece? ¿Firewall drop post-migración?
- Conectividad **desde** `10.0.0.10` hacia `10.0.0.19` (ping/traceroute) para aislar si es downstream wireless.
- Logs del equipo en la ventana de migración (¿reinicio, cambio de config?).

---

## 3. Broadcast / drops (dato adicional)

- `ip -s link` (uptime 225d):
  - `eno0` WAN: 11.443.322 dropped RX
  - `eno1` 10.0.0.3/24: 9.221.456 dropped
  - `eno2` 10.0.0.41/24: **20.013.428 dropped** (peor)
  - `eno3` 10.0.0.58/24: 9.588.575 dropped
- `IpExt: InBcastPkts 9.163.769` vs `InMcastPkts 140` → storm broadcast L2, no multicast.
- `IcmpInDestUnreachs 1.456.016` correlaciona con destinos 10.1.0.x inalcanzables.

No es crítico (host load 0.35, sin `InNoRoutes`), pero explica parte de los drops y conviene revisar loops o tormentas en `10.0.0.41/24`.

---

## 4. Validación post-tuneo y próximos pasos

- Re-validado 10 min post-tuneo: SNMP queue distribuida en 25 workers, preprocessing `queued 221` (aún alto, monitorear 30 min; si persiste >200 subir `StartPreprocessors` 16→24).
- Red 10.1.0.x sigue 100% loss — independiente del tuneo, requiere intervención en `10.0.0.10`.
- Recomendación: mantener `Timeout=4` y `UnreachableDelay` actuales; no tocar Telegram hasta resolver red.

---

*Generado 2025-09-15 desde zabbix-Sitio-A, modo solo lectura + tuneo autorizado. Contacto: ASG.*
