# Gráficos y widgets — modelo real, patrones y receta ("armá un gráfico")

Scope: Zabbix 7.4 en Sitio-A. Aplica al dashboard **Global view (dashboardid=1)** y a cualquier
gráfico de host. Todo lo de acá está **verificado contra la base** el 2026-10-28, no de memoria.

Regla de oro: un gráfico no es un objeto de presentación. Es un objeto de datos
(`graphs`) que el dashboard solo referencia. Si se rompe el `graph`, el widget queda
"Widget is not fully configured" — no al revés.

---

## 1. Modelo en una imagen

```
items (datos)  ──1:N──  graphs_items  ──N:1──  graphs
                                                  │
                                    widget_field.value_graphid (type=6)
                                                  │
                                               widget (type='graph')
                                                  │
                                          dashboard_page ── dashboard
```

Consecuencias directas:

- Un `graph` puede vivir sin widget (huérfano) y un widget puede apuntar a un `graph` inexistente.
- Borrar un `graph` **arrastra** sus `widget_field` (FK `ON DELETE CASCADE`) → widget vacío.
- Borrar un `item` **arrastra** sus `graphs_items`; si el `graph` queda sin ítems, el widget se ve roto.
- Los `graph` descubiertos por LLD (`flags=4`) **no se editan por API**: se cambia el prototipo.

## 2. Códigos verificados (7.4)

`graphs`

| Campo | Valor | Significado |
|---|---|---|
| `graphtype` | 0 / 1 / 2 / 3 | normal / apilado / torta / torta 3D |
| `flags` | 0 / 4 | manual / descubierto por LLD |
| `templateid` | 0 o id | 0 = local del host |
| `width`/`height` | px | 900x200 estándar del proyecto |

`graphs_items`

| Campo | Valor | Significado |
|---|---|---|
| `drawtype` | 0 / 1 / 2 / 5 | línea / área rellena / línea gruesa / **línea con gradiente** |
| `calc_fnc` | 1 / 2 / 4 | min / avg / max |
| `yaxisside` | 0 / 1 | eje izquierdo / derecho |
| `sortorder` | entero | orden de la leyenda (menor primero) |
| `type` | 0 | valor simple (el único que usamos) |

`widget`

| Campo | Valor | Significado |
|---|---|---|
| `type` | `graph` | gráfico clásico (81 en dashboard 1) |
| `type` | `svggraph` | gráfico nuevo con datasets (400 en el resto de dashboards) |
| `width`/`height` | columnas/filas | grilla del dashboard (72 columnas de ancho) |
| `x`/`y` | posición | esquina superior izquierda |

`widget_field`

| `type` | Columna | Uso |
|---|---|---|
| 0 | `value_int` | enteros / flags |
| 1 | `value_str` | texto (`reference`, colores) |
| 2 | `value_groupid` | grupos |
| 3 | `value_hostid` | hosts |
| 4 | `value_itemid` | ítems |
| **6** | **`value_graphid`** | **gráficos — OBLIGATORIO para `graphid.0`** |

Campos que usa un widget `graph`: `reference` (type 1, obligatorio, único) y
`graphid.0` (type 6). Nada más, salvo `show_legend`/`source_type` en casos puntuales.

## 3. Patrones golden (usar tal cual)

### 3.1 Uplink de nodo

Graph `Interface PUBLICA(): Network traffic` — 900x200, `show_legend=1`, `flags=4` (descubierto).

| Serie | drawtype | color | sortorder | calc_fnc |
|---|---|---|---|---|
| `net.if.in[ifHCInOctets.N]` | 5 (gradiente) | `199C0D` | 0 | 2 |
| `net.if.out[ifHCOutOctets.N]` | 5 | `F63100` | 1 | 2 |

Widget: `NODO x - MKT <host> - <velocidad>`, 46x6.

### 3.2 VLANs combinadas por nodo

Graph `MKT <últimos 3 dígitos> - VLANs` — 900x200, `show_legend=1`, **manual** (`flags=0`).

1. **Salidas primero**, coloreadas, `drawtype=2`, `sortorder` 0..N-1:
   `F63100`, `00A65A`, `8A2BE2`, `2774DD`, `FF8C00`, `0000FF`, `00BFFF`, `DC143C`
2. **Entradas después**, grises, `drawtype=0`, `sortorder` N..2N-1:
   `999999`, `888888`, `A9A9A9`, `BBBBBB`, `D3D3D3`, `696969`.
   Con más de 6 VLANs la lista de grises **se repite desde el principio**
   (verificado en `MKT 702 - VLANs`, 8 pares = 16 series).

Ambas `calc_fnc=2`. Widget `MKT <n> - VLANs`, 72x7 a 72x10.

### 3.3 Usuario dedicado (PPPoE)

Graph `Usuario <pppoe-X>` — 500x100, `show_legend=0`, manual.

| Serie | drawtype | color | sortorder |
|---|---|---|---|
| `net.ppp.out[<pppoe-X>]` | 0 | `F63100` | 0 |
| `net.ppp.in[<pppoe-X>]` | 5 (gradiente) | `199C0D` | 1 |

Widget `Usuario <pppoe-X>`, 36x5.

### 3.4 CPU / disco / RAM por trapper

Gráficos provistos por la template (ej. 8408, 8409…) y widgets `gauge`.
No se crean a mano: siguen a la template "Mikrotik CHR" (10885).

## 4. Receta "armá un gráfico" (~10 minutos)

### Paso 0 — identificar ítems (read-only)

```sql
SELECT i.itemid, i.status, i.key_, i.name
FROM items i JOIN hosts h ON h.hostid=i.hostid
WHERE h.host='SW-ejemplo-601' AND i.key_ LIKE 'net.vlan.%'
ORDER BY i.key_;
```

Solo se usan ítems con `status=0`. Si el ítem está deshabilitado, el gráfico se ve roto.

### Paso 1 — backup mínimo (2 minutos, siempre)

```bash
ssh zabbix@Sitio-A "docker exec -i zabbix-postgres pg_dump -U zabbix -d zabbix \
  -t graphs -t graphs_items -t widget -t widget_field -t dashboard -t dashboard_page -t ids" \
  > /opt/monitoring/graficos-backup-$(date +%F).sql
```

Más el JSON crudo del dashboard si se va a tocar su estructura
(ver `docs/dashboard-update.md`, sección 2).

### Paso 2 — crear el graph (API, no SQL)

```bash
# graph.create con gitems; el nombre sigue el patrón de la sección 3
curl -s -H 'Content-Type: application/json-rpc' -H "Authorization: Bearer $ZTOKEN" \
  -d '{"jsonrpc":"2.0","method":"graph.create","params":{
        "name":"MKT 601 - VLANs","width":900,"height":200,"graphtype":0,"show_legend":1,
        "gitems":[{"itemid":"<id_salida>","drawtype":2,"color":"F63100","sortorder":0,"calc_fnc":2},
                  {"itemid":"<id_entrada>","drawtype":0,"color":"999999","sortorder":1,"calc_fnc":2}]},"id":1}' \
  https://127.0.0.1/api_jsonrpc.php
```

`graph.update` sirve para re-colorear/reordenar, pero **falla con "Cannot update a discovered graph"**
si `flags=4`: en ese caso se edita el **graph prototype** y se fuerza la LLD.

### Paso 3 — colgar el graph de un widget

Si el widget ya existe (caso normal cuando "dejó de graficar"):

```sql
-- dejar UN solo graphid.0, apuntando al graph correcto
DELETE FROM widget_field WHERE widgetid = <widgetid> AND name = 'graphid.0';
INSERT INTO widget_field (widget_fieldid, widgetid, name, type, value_int, value_str, value_graphid)
SELECT (SELECT max(widget_fieldid)+1 FROM widget_field), <widgetid>, 'graphid.0', 6, 0, '', <graphid>;
```

Si hay que crear el widget, o mover/reemplazar widgets: `dashboard.update` con payload completo
(ritual obligatorio en `docs/dashboard-update.md`). **Nunca** payload parcial.

### Paso 3b — forzar la LLD de VLANs tras cambiar la macro

Cambiar `{$Sitio-A.VLAN.MATCHES}` **no** dispara la LLD y el mapper republica el
mismo JSON cada 30 min (mismo valor = sin rediscover). Receta verificada:

1. Publicar el mapa con el **mismo contenido en orden invertido** (string
   distinto → el master cambia → corre la LLD con la macro nueva).
2. Publicar el mapa real.
3. `config_cache_reload` antes de publicar, para que el server lea la macro nueva.

La LLD de VLANs crea/deshabilita los ítems según el filtro; verificar
`net.vlan.in/out[ifHCInOctets.<idx>]` con `status=0`.

### Paso 4 — recargar caché

```bash
ssh zabbix@Sitio-A "docker exec zabbix-server zabbix_server -R config_cache_reload"
```

Necesario si se crearon ítems/gráficos por API antes de verlos en la web.

### Paso 5 — reparar el generador de IDs (si se insertó por SQL)

**Crítico.** Zabbix reserva IDs en la tabla `ids`. Un `INSERT` directo no la actualiza y el próximo
objeto creado por API colisiona:

```sql
UPDATE ids SET nextid = (SELECT max(widget_fieldid)+1 FROM widget_field) WHERE table_name='widget_field';
UPDATE ids SET nextid = (SELECT max(graphid)+1 FROM graphs)               WHERE table_name='graphs';
UPDATE ids SET nextid = (SELECT max(gitemid)+1 FROM graphs_items)         WHERE table_name='graphs_items';
UPDATE ids SET nextid = (SELECT max(widgetid)+1 FROM widget)              WHERE table_name='widget';
```

Verificar: `SELECT table_name, nextid FROM ids WHERE table_name IN ('widget_field','widget','graphs','graphs_items');`
→ cada `nextid` debe ser **max+1**.

### Paso 6 — verificar (una sola query)

```sql
-- dashboard 1: widgets graph rotos (sin graphid, graph inexistente o sin ítems habilitados)
SELECT p.name AS page, w.widgetid, w.name, coalesce(f.value_graphid,0) AS graphid,
       (SELECT count(*) FROM graphs_items gi JOIN items i ON i.itemid=gi.itemid
         WHERE gi.graphid=f.value_graphid AND i.status=0) AS items_ok
FROM widget w
JOIN dashboard_page p ON p.dashboard_pageid=w.dashboard_pageid
LEFT JOIN widget_field f ON f.widgetid=w.widgetid AND f.name='graphid.0'
WHERE p.dashboardid=1 AND w.type='graph'
  AND (f.value_graphid IS NULL
       OR NOT EXISTS (SELECT 1 FROM graphs g WHERE g.graphid=f.value_graphid)
       OR (SELECT count(*) FROM graphs_items gi JOIN items i ON i.itemid=gi.itemid
            WHERE gi.graphid=f.value_graphid AND i.status=0)=0);
```

Resultado esperado: **0 filas**. Cualquier fila es un widget a reparar (paso 3).

---

### 4.7 Sumar un nodo nuevo a un gráfico de suma (ítems calculados)

Patrón usado por `LAN - TOTAL` (graph 8511): el gráfico **no** dibuja los ítems de cada
nodo, dibuja dos **ítems calculados** en el router de borde que suman las interfaces.

```
net.if.in.lan_sum[eth_trunk_chr]   (itemid 134082, type 15, units bps)
  last(//net.if.in[ifHCInOctets.96]) + ... + last(//net.if.in[ifHCInOctets.32])
```

- `//key` significa **el mismo host** del ítem calculado (el borde). No es "cualquier host":
  si lo fuera, la suma sería ambigua porque varias equipos tienen `ifHCInOctets.33`.
- Para agregar un nodo hay que sumar **la interfaz del borde hacia ese nodo**, no la del
  nodo: `GigabitEthernet0/1/8(ejemplo704)` es `ifIndex .32`. Sumar además el PUBLICA del
  704 duplicaría el tráfico.
- `item.update` con `params` valida la expresión (usar API, no SQL, para no dejar una
  fórmula inválida cacheada). Después, `config_cache_reload`.
- Los calculados tienen `delay 3m`: el valor nuevo aparece en el siguiente ciclo.
  Verificación: el valor calculado debe igualar la suma de los `last()` de las fuentes.

**Checklist**

1. Identificar la interfaz del borde hacia el nodo nuevo (`name ILIKE '%ejemplo<n>%'`).
2. Confirmar que sus ítems in/out están `status=0` y tienen datos frescos.
3. Backup de las 2 filas de `items` (+ nombre del graph y del widget).
4. `item.update` (params y nombre) en los dos calculados → `graph.update` (título).
5. `config_cache_reload`; esperar un ciclo de 3m y comparar valor vs suma de fuentes.

## 5. Minas conocidas (cada una costó horas)

| # | Mina | Síntoma | Regla |
|---|---|---|---|
| 1 | `INSERT` SQL sin actualizar `ids` | el próximo widget/graph creado por API da duplicado | Paso 5 siempre |
| 2 | `widget_field` sin `type=6` | el widget queda vacío aunque la fila exista | tipo 6 para `value_graphid` |
| 3 | Borrar `graphs`/`items` | cascade borra `widget_field` → "not fully configured" | re-apuntar después de borrar |
| 4 | `template.delete` | cascade deshabilita/borra ítems y gráficos descubiertos de los hosts | verificar bindings tras tocar templates |
| 5 | Editar graph descubierto por API | "Cannot update a discovered graph" | cambiar el **prototype** y forzar LLD |
| 6 | `selectGItems` | devuelve vacío | usar `selectGraphItems` en `graph.get` y `graphprototype.get` |
| 7 | "Change per second" en 7.4 | valores crudos (Tbps absurdos) | preprocessing **type 10, params vacío**, antes del multiplicador |
| 8 | Multiplicador | — | `type 1`, `params "8"` (string) |
| 9 | Ítem master de la LLD vacío | los ítems descubiertos se vacían y los widgets se rompen | el mapa debe publicarse siempre con datos |
| 10 | Whitelist LLD apuntando a un template borrado | "0 dedicadas" → LLD vacía todo | la macro debe leerse del template **vivo** (10885) |
| 11 | Ítem trapper creado por API | "item not monitored" | `config_cache_reload` |
| 12 | `dashboard.update` parcial | borra páginas/widgets ausentes | payload completo, GET→backup→PUT |
| 13 | Gráfico manual con el mismo nombre que uno descubierto | dos gráficos, widgets apuntando a cualquiera | manuales solo para nombres que la LLD no genera |
| 14 | Tablero con más de **64 filas** | `is out of bounds` al crear/actualizar | el grid es 72x64 por página: bajar alturas, no reordenar |
| 15 | `configuration.export` con `options.dashboards` | `unexpected parameter "dashboards"` (7.4) | el backup real es `dashboard.get` + `pg_dump` de `dashboard*`/`widget*` |
| 16 | Gauge sin `reference` en el GET | el clon no la trae y el `assert` falla | los gauges viejos no la llevan; no exigirla al clonar |
| 17 | Interfaz con ifIndex nuevo (PUBLICA 91 -> 112) | la LLD crea los items pero **no** el graph: el nombre del graph huérfano del ifIndex viejo colisiona (mismo `{#IFDESCR}`) | borrar el graph huérfano, forzar `net.if.map` (invertido + real) y dejar que la LLD cree el graph (`flags=4`); re-apuntar el widget. **Nunca** crear el graph a mano: además de ser deuda, vuelve a bloquear a la LLD por el nombre (caso 13178 -> 13180) |

## 6. Inventario actual (2026-10-28)

| Objeto | Patrón | Ejemplo |
|---|---|---|
| Uplinks NODOS | 13068, 13065, 13071, 13057, 13060, 13062 (+13157 de 501, 13155 de 502, 13206 de 401) | widgets 67526, 67527, 67521, 67522, 67517, 67988, 68254, 68258, 68398 |
| VLANs por nodo | `MKT <n> - VLANs` 13074–13078, 13176 (501), 13177 (502), 13211 (401) | widgets 67545, 67546, 67548, 67547, 67543, 67989, 68262, 68263, 68402 |
| Dedicados | `Usuario <pppoe-X>` 13089–13096 | widgets 67621–67628 |
| CPU/RAM/disco | template 10885 + gauges | widgets 67531, 67533, 67535, 67537, 67518, 68399-68401 |

<a id="backend-ids"></a>

## 7. Dónde tocar cada cosa (mapa rápido)

| Necesidad | Dónde |
|---|---|
| Cambiar datos de un gráfico descubierto | graph prototype en template 10885 → publicar mapa (LLD) |
| Cambiar datos de un gráfico manual | `graph.update` (API) |
| Re-apuntar un widget | `widget_field` (`graphid.0`, type 6) o `dashboard.update` completo |
| Reordenar/re-colorear | `graphs_items.sortorder` / `.color` vía `graph.update` |
| Agregar/quitar series | `graph.update` con la lista `gitems` completa |
| Reparar el generador de IDs | tabla `ids` (paso 5) |
| Verificar salud | query del paso 6 |
