# Alta de observabilidad en un sitio (D21)

Procedimiento para llevar la capa de observabilidad a un cliente **por primera
vez**. Es un runbook de orden, no de mecánica: los detalles de cada pieza están
en `docker/observability/README.md`, `docs/agregar-host.md` y
`docs/clases-de-incidente.md`. Acá solo se dice **qué se hace, en qué orden y
cómo se sabe que salió bien**.

> Este documento es genérico: no lleva nombres de cliente, IPs ni grupos.
> Lo que el sitio complete (mediciones, grupo de Zabbix, servicios críticos)
> va al repo privado del cliente, bajo `client/`.

## 0. Antes de tocar nada

| Requisito | Cómo se verifica |
| --- | --- |
| Docker Compose v2 en el servidor | `docker compose version` |
| Sincronía de reloj (NTP) | `timedatectl status` → `System clock synchronized: yes` |
| Acceso al repo privado del cliente | clonar/actualizar con `merge` desde `upstream/main` |
| Ventana acordada | el stack no reinicia Zabbix: solo agrega contenedores |

El reloj importa: **Loki rechaza líneas con timestamp futuro**. Un servidor
desincronizado hace que los logs "desaparezcan" del dashboard sin error visible.

## 1. Decidir el perfil (medir, no suponer)

Medir en el servidor del sitio, con Zabbix ya corriendo:

```bash
free -m | awk 'NR==2{printf "RAM total %s MB, libre %s MB\n",$2,$7}'
df -h /opt/monitoring    # DATA_DIR
docker stats --no-stream  # consumo actual de Zabbix
```

| Perfil | Condición (ADR D8) | Qué se instala |
| --- | --- | --- |
| Completo | ≥ 4 GB RAM **libres** y ≥ 20 GB disco libre por encima del uso actual | Loki + Grafana + Alloy + rsyslog |
| Reducido | Menos RAM, pero disco suficiente | Solo rsyslog + Alloy (envío a colector central, si el cliente lo autoriza) |
| Sin logs | Disco por debajo del mínimo operativo | Se queda Zabbix-only y se documenta la limitación |

Consumo medido en el lab (idle): Grafana ~400 MB, Loki ~80 MB, Alloy ~95 MB,
rsyslog ~2 MB. Los topes por contenedor (`GRAFANA_MEM_LIMIT`, `LOKI_MEM_LIMIT`,
…) hacen que un pico no se lleve puesto a Zabbix.

**Registrar la medición** en el repo del cliente. El perfil se decide con el
número, no con el modelo del servidor.

## 2. Traer el código

El merge se hace en un clon temporal de la laptop (o en el server y se
transfiere por bundle), **no** directo en el server: la deploy key de `origin`
es read-only. Después el server se alinea:

```bash
# en el clon temporal de la laptop
git fetch upstream && git merge upstream/main
git push origin main
# en el server del sitio
cd /opt/monitoring/zbx-in-docker
git fetch origin && git merge --ff-only origin/main
```

Detalle en `ops/docs/repos-clientes.md`. Los dashboards, consultas y mapas
genéricos llegan por merge; los del sitio los genera `scripts/` en `client/`.
No se copian a mano: un archivo copiado se desactualiza y nadie se entera.

## 3. Configurar `.env` del sitio

Mínimo a revisar en `docker/.env` (plantilla en `.env.example`):

| Clave | Qué define |
| --- | --- |
| `DATA_DIR` | raíz de datos (Loki, Grafana, rsyslog, Alloy) |
| `SYSLOG_BIND_IP` | **IP de gestión**, nunca la WAN |
| `SYSLOG_PORT` | puerto del receptor (1514 por defecto) |
| `LOKI_RETENTION` | días de logs que se guardan |
| `LOKI_INGESTION_RATE_MB` / `_BURST_MB` | techo de ingesta: un equipo ruidoso no llena el disco |
| `GRAFANA_MEM_LIMIT`, `LOKI_MEM_LIMIT`, … | topes por contenedor (paso 1) |
| `GF_ADMIN_USER` / `GF_ADMIN_PASSWORD` | administración de Grafana |
| `GF_ZABBIX_USER` / `GF_ZABBIX_PASSWORD` | usuario Zabbix de **solo lectura** |
| `ZBX_API_TOKEN` | token para el datasource Infinity (tablas en español) |
| `ZBX_API_URL` | URL de la API (default `http://127.0.0.1/api_jsonrpc.php`). Si el nginx del sitio está bindeado a la IP pública, poné la URL pública o la del contenedor |
| `TZ` | zona horaria que usan rsyslog y Grafana |

Ninguna de esas claves se versiona.

## 4. Preparar datos y credenciales

Seguir `docker/observability/README.md` § *Requisitos previos*:

1. `mkdir` de `loki`, `grafana`, `rsyslog`, `alloy` y los `chown` por UID
   (Loki 10001, Grafana 472, rsyslog 101).
2. Usuario Zabbix de solo lectura + token de API (dos pasos: `token.create` y
   `token.generate`).
3. Token de service account de Grafana para el digest (`GF_READ_TOKEN`).

## 5. Abrir solo el puerto del receptor

Regla: **Grafana y Loki no publican puertos**; se consultan por el proxy de
Grafana. La única excepción es el receptor syslog.

| Origen | Destino | Puerto | Protocolo |
| --- | --- | --- | --- |
| VLAN de gestión | IP de gestión del servidor | 1514 | TCP y UDP |

Nada desde la WAN. Si el firewall del sitio no permite ese flujo, los equipos
mandan logs a la nada y el dashboard queda vacío sin error.

## 6. Habilitar syslog en los equipos

Empezar por **pocos y representativos**: el core, un access y el equipo más
ruidoso. La auditoría mostró que uno o dos equipos generan la mayor parte del
volumen; medirlos primero evita dimensionar con un promedio que no existe.

Requisitos del emisor:

- RFC 5424 con zona horaria (`Z` u offset) si el equipo lo soporta.
- Si el equipo solo hace RFC 3164 (sin año), rsyslog sella con su hora de
  recepción: funciona, pero se pierde la hora de origen.
- Trap `informational` (o el nivel acordado). `debug` multiplica el volumen sin
  agregar valor operativo.

Ejemplos por familia (ajustar a la sintaxis del equipo):

```
# Cisco IOS / NX-OS
logging host <IP_GESTION> transport udp port 1514
logging trap informational

# MikroTik RouterOS
/system logging action set remote remote=<IP_GESTION> remote-port=1514
/system logging add topics=info,critical,error action=remote

# Linux (rsyslog del propio host)
*.* @<IP_GESTION>:1514
```

Verificación inmediata, desde el servidor:

```bash
tail -f "$DATA_DIR"/rsyslog/*.log | head    # llegan líneas de ese equipo
```

## 7. Cargar el contexto del sitio

En el repo del cliente, bajo `client/` (el genérico queda intacto):

1. `client/servicios.yml` — qué es crítico y cómo se llama para el cliente
   (esquema en `docs/clases-de-incidente.md`).
2. `client/docker/observability/trafico/<sitio>.yml` — inventario de enlaces y bocas.
3. `client/docker/observability/maps/<sitio>.yml` — topología de los mapas.
4. `client/docker/observability/grafana/dashboards/` — salida de los generadores.
5. `client/docker/docker-compose.obs-<sitio>.yml` — monta ese set en Grafana
   (`grafana.volumes: !override` con el directorio del sitio en
   `/var/lib/grafana/dashboards-site`).

Si los ítems del sitio **no** siguen la convención del simulador, el inventario
lo declara por interfaz: `item_in` / `item_out` con el **nombre exacto** del ítem
en Zabbix, y `unit: bps` cuando los valores vienen en bits/s (la capacidad sigue
en Mbps y el generador ajusta los umbrales). Las secciones sin ítems (por
ejemplo PON o WiFi) se omiten y no generan tarjeta. En el mapa, un nodo
representativo sin host en Zabbix (un par en tándem, una VM sin agente) lleva
`hostless: true`; si la convención de tráfico del simulador no aplica, el
topológico puede fijar `trafico: false` y la tarjeta muestra solo el estado.

Después, regenerar y verificar:

```bash
S=client/docker/observability
python3 scripts/gen_servicios.py client/servicios.yml --resolve --salida "$S/grafana/dashboards"
python3 scripts/gen_trafico.py --inventario "$S/trafico" --salida "$S/grafana/dashboards"
python3 scripts/gen_map.py --resolve --mapas "$S/maps" --salida "$S/grafana/dashboards"
bash scripts/check_site.sh       # o check_all.sh, que delega si existe client/
```

Los generadores escriben en el set del sitio, **no** en `docker/observability/…`.
`gen_servicios.py` **exige** la ruta del YAML y `--resolve`: sin argumentos usa
el fixture del laboratorio y falla por falta de `hostids`. `gen_trafico.py`
toma todos los inventarios del directorio y genera un dashboard por sitio: los
nombres de host de ese dashboard son del sitio **a propósito** (es un artefacto
generado, no un valor escrito a mano).

## 8. Levantar el stack

```bash
cd docker
docker compose -f docker-compose.yml -f docker-compose.observability.yml \
  -f ../client/docker/docker-compose.cf-flexible.yml \
  -f ../client/docker/docker-compose.obs-<sitio>.yml \
  --profile observability up -d
```

En un sitio **no** se usa `docker-compose.lab.yml` (ese es del laboratorio). Los
overrides de `client/` son los del sitio (TLS y set de dashboards).

## 9. Verificar (no opcional)

| Qué | Cómo |
| --- | --- |
| Coherencia general | `bash scripts/check_site.sh` → `TODO OK` (o `check_all.sh`, que delega) |
| Dashboards con datos | abrir `Estado de la Red` (semáforos + salud) y `Tráfico de Red` |
| Logs llegando | `python3 scripts/preguntar.py "buscar <texto conocido>"` |
| Digest | `python3 scripts/digest.py` |
| Sin OOM | `docker inspect -f '{{.State.OOMKilled}}' zbx-loki zbx-grafana` → `false` |

## 10. Medir 48 h antes de fijar retención

Con syslog habilitado en los equipos elegidos, dejar correr **48 h** y medir:

```bash
python3 scripts/medir_volumen.py --dias 2            # spike de 48 h
python3 scripts/medir_volumen.py --dias 7            # semana completa
python3 scripts/medir_volumen.py --dias 2 --json     # para el repo del cliente
```

El script cuenta líneas/día contra Loki, toma el tamaño crudo de rsyslog y
proyecta disco a 7/30/90 días. El **factor de compresión es un supuesto
explícito** (`--factor`, 5 por defecto): no se presenta como medición.

Con esos números:

```
disco = líneas/día × bytes/línea comprimido × días de retención
```

Ajustar `LOKI_RETENTION` y los topes de ingesta. **Hasta medir, no se promete
retención ni se promete que entra en el disco.**

## 11. Rollback

```bash
cd docker
docker compose -f docker-compose.yml -f docker-compose.observability.yml \
  --profile observability stop
```

Zabbix sigue funcionando igual: la observabilidad es un consumidor. Los datos
quedan en `DATA_DIR` para reintentar sin volver a recolectar.

## 12. Cierre del alta

- [ ] Perfil decidido con medición y registrado en el repo del cliente.
- [ ] `.env` completo, sin secretos versionados.
- [ ] Firewall: solo 1514/tcp+udp desde gestión.
- [ ] Syslog habilitado en los equipos acordados y verificado.
- [ ] `servicios.yml`, inventario de tráfico y mapas del sitio cargados.
- [ ] `check_all.sh` en `TODO OK`.
- [ ] 48 h medidas; retención y topes fijados con el número.
- [ ] `GF_READ_TOKEN` configurado y digest probado.
- [ ] Números finales (líneas/día, disco usado, RAM por componente) en el repo
      del cliente.
