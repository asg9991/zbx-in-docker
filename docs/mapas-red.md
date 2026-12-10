# Mapas de red por cliente

Procedimiento curado para levantar uno o varios mapas de red en un sitio.
El insumo es un **prompt con el orden de los equipos**; el resto lo hace el
generador.

---

## 1. El prompt (lo que se le pide al agente)

Se completa y se pega tal cual. Lo importante es el **orden por nivel** y los
**enlaces**; los nombres son los hosts de Zabbix.

```text
Armá el mapa de red del sitio <CLIENTE> con slug <slug-del-mapa>.

Niveles, de izquierda a derecha (uno por línea):
  nivel 0: <host-zabbix>            # p. ej. FW-SITIO
  nivel 1: <host-zabbix>
  nivel 2: <host-zabbix>, <host-zabbix>
  nivel 3: <host-zabbix>, <host-zabbix>

Enlaces (origen -> destino):
  <host> -> <host>
  <host> -> <host>

Etiquetas visibles (si el host de Zabbix no se entiende):
  <host>: <etiqueta>
```

### Contrato del agente

1. Crear `client/docker/observability/maps/<slug>.yml` en el repo del cliente
   (el genérico no lleva mapas de sitio) con:
   - `slug`, `title`, `folder: Tecnico`
   - `layout` (ver defaults abajo)
   - `nodes`: `name` (host en Zabbix), `label`, `level`, `icon`
   - `edges`
2. **No escribir `hostid`**: se resuelve con la API.
3. Icono según la clase (tabla de abajo). Si no está claro, `server`.
4. Ejecutar:
   ```bash
   ZBX_API_URL=http://127.0.0.1/api_jsonrpc.php \
   python3 scripts/gen_map.py --resolve
   ```
5. Verificar (checklist §5) y reportar el `uid` generado.

### Iconos por clase

| Clase | Icono | Clase | Icono |
| --- | --- | --- | --- |
| Firewall | `shield` | Servidor | `server` |
| Router / Switch | `exchange` | ONU | `plug` |
| Core | `sitemap` | PBX / Voz | `monitor` |
| OLT | `bolt` | UPS / Energía | `bolt` |
| AP / WiFi | `wifi` | Base de datos | `database` |
| Cloud / Internet | `cloud` | Cámara / IoT | `process` |

---

## 2. Archivo de topología

```yaml
slug: cliente-norte           # define uid = mapa-cliente-norte
title: Mapa - Norte
folder: Tecnico

layout:
  node_w: 180        # ancho de la tarjeta
  node_h: 72         # alto: icono+nombre / estado / trafico
  icon_size: 26
  x_gap: 240
  y_gap: 24
  origin_x: 30
  origin_y: 80
  zone_pad: 22
  line_color: "#3c5168"
  line_size: 1.6

# Bandas de fondo con titulo. from/to son niveles (columnas).
zones:
  - {title: "Internet / Proveedores", from: 0, to: 0, color: "#0e1822"}
  - {title: "Borde",                  from: 1, to: 1, color: "#12202c"}
  - {title: "Nucleo",                 from: 2, to: 2, color: "#152634"}

nodes:
  - {name: FW-NORTE, label: Firewall, level: 0, icon: shield}
  - {name: RTR-NORTE, label: Router, level: 1, icon: exchange}
  - {name: SW-CORE, label: Core, level: 2, icon: sitemap}

edges:
  - [FW-NORTE, RTR-NORTE]
  - [RTR-NORTE, SW-CORE]
```

### Parámetros

| Campo | Efecto |
| --- | --- |
| `level` | columna (0 = izquierda). El generador centra cada columna |
| `icon` | icono de Grafana; si se omite, la tarjeta queda sin icono |
| `hostless: true` | nodo representativo **sin host** en Zabbix (par en tándem, VM sin agente): no se resuelve, se dibuja gris con `sin monitoreo` y queda fuera de la tabla de problemas |
| `trafico: false` (top-level) | omite la línea de tráfico de las tarjetas (la convención de ítems del simulador no aplica a un sitio real); el estado sigue |
| `zones` | bandas de fondo con título; `from`/`to` son niveles |
| `x_gap` / `y_gap` | separación horizontal / vertical |
| `node_w` / `node_h` | tamaño de la tarjeta |
| `icon_size` | lado del icono |
| `zone_pad` | margen de la banda respecto de los nodos |
| `origin_x` / `origin_y` | origen del dibujo |
| `line_color` / `line_size` | estilo de las conexiones |

La tarjeta muestra **nombre, estado** (`OK` / `N problemas`) y el **tráfico de
entrada total** del equipo (suma de sus bocas). El color del icono es el estado:
verde sin problemas, rojo con problemas activos. Un equipo sin interfaces de
tráfico muestra `-`. Un nodo `hostless` no consulta estado ni tráfico: su tarjeta
dice `sin monitoreo` y sirve para representar el par o la VM que no está en
Zabbix.

---

## 2bis. Drill-down: del nodo al problema y al tráfico

Cada nodo ofrece **dos** enlaces:

1. **`/d/equipo?var-host=<host>&var-hostid=<hostid>`** — el detalle del equipo:
   contador y tabla de problemas, **tráfico por interfaz** (entrada/salida y
   utilización) y logs de ese equipo (`{job="syslog", host="$host"}`).
2. **`/d/red-capacidad`** — el panel de tráfico completo del sitio, con un panel
   por enlace.

Para equipos sin métricas de tráfico (UPS) el segundo enlace sirve igual: el
primero ya lleva a sus problemas y logs.

Infinity **interpola variables dentro del body** (`src/interpolate.ts`), por eso
`problem.get` recibe `"hostids": ["${hostid}"]` y Grafana lo reemplaza con el
valor de la URL.

Regla: nunca linkear a `problemas` a secas desde un equipo; siempre pasar
`var-host` y `var-hostid`.

---

## 3. Varios mapas en un mismo cliente

Un archivo por mapa. Cada uno genera su dashboard con `uid = mapa-<slug>` y se
enlazan entre sí automáticamente.

```
maps/
  cliente-norte.yml       -> /d/mapa-cliente-norte
  cliente-sur.yml         -> /d/mapa-cliente-sur
  cliente-datacenter.yml  -> /d/mapa-cliente-datacenter
```

Para un cliente con muchas sedes (como el caso real con varias zonas), se
recomienda **un mapa por zona** y no un mapa gigante: se lee mejor y cada uno
se actualiza sin tocar el resto.

---

## 4. Generación

```bash
# todos los mapas del directorio, resolviendo hostid por nombre
python3 scripts/gen_map.py --resolve --mapas client/docker/observability/maps \
  --salida client/docker/observability/grafana/dashboards

# uno solo
python3 scripts/gen_map.py --resolve client/docker/observability/maps/cliente-norte.yml \
  --salida client/docker/observability/grafana/dashboards
```

Requiere `ZBX_API_TOKEN` (en `docker/.env` o en el entorno) y `ZBX_API_URL`
(default `http://127.0.0.1/api_jsonrpc.php`, la API detrás de nginx). `--resolve`
solo completa los nodos que no tienen `hostid` en el archivo: agregar un equipo
al mapa es agregar la línea y volver a correr el generador.

---

## 5. Checklist de aceptación

1. El dashboard responde 200 en `/d/mapa-<slug>`.
2. Todos los nodos monitoreados tienen datos: una consulta por nodo (N/N);
   los `hostless` no consultan y se ven grises.
3. Los equipos con problemas activos se ven **rojos** y coinciden con la tabla.
4. La tabla "Problemas de los equipos del mapa" lista solo hosts del mapa.
5. El menú **Mapas** lista todos los mapas del sitio.
6. `python3 scripts/gen_queries.py --check` sigue limpio.

---

## 6. Geomap (coordenadas)

Ademas de los mapas Canvas generados, la pestana **Mapas** puede incluir un
dashboard **Geomap** (`mapa-geo`) con los equipos ubicados por coordenadas.
El panel usa la capa de marcadores de Grafana y consulta el inventario de
Zabbix (`host.get` con `selectInventory` y `selectTriggers`):

- La ubicacion sale de `location_lat` / `location_lon` del host (Inventario).
- El color del marcador es la severidad maxima de los problemas activos
  (verde = sin problemas, azul/amarillo/naranja/rojo/rojo oscuro = 1..5).
- El clic abre `/d/equipo?var-host=<host>&var-hostid=<id>` (el detalle
  filtra problemas y trafico por ambos).
- La vista inicial es fija (centro del lab, zoom 17) para que no se aleje en
  cada refresco; en un sitio se ajusta el centro a su ubicacion.

Es el mismo criterio que el widget Geomap de Zabbix: los hosts sin coordenadas
no se dibujan. En el lab los equipos simulados ya tienen coordenadas; en un
sitio se cargan al dar de alta el equipo.

## 7. Problemas conocidos

| Síntoma | Causa | Solución |
| --- | --- | --- |
| Todos los nodos verdes con problemas activos | Se usó `trigger.get` para el estado | El generador usa `problem.get`; no cambiar |
| Icono gris en vez de verde/rojo | El `fill` no está atado al campo numérico | Verificar `config.fill.field = c_<i>` y el threshold del panel |
| Nodo sin datos | `hostid` incorrecto o host inexistente | Correr con `--resolve`; revisar el nombre exacto del host |
| El drill-down lista problemas de otros equipos | El link no pasó `var-hostid` | Regenerar el mapa con `gen_map.py` (los links los arma el generador) |
| Flechas superpuestas | Dos equipos comparten columna y fila | Separar los `level` o aumentar `y_gap` |
| Icono no aparece | Nombre de icono inexistente | Usar solo los de la tabla §1 |
