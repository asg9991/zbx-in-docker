# Tráfico de Red: hub resumen + detalles (diseño)

Investigación pedida el 2026-12-03 para reemplazar el dashboard único de
tráfico por una entrada resumida con drill-down. Punto de partida: los
dashboards de Zabbix del cliente Todd.

## 1. Lo que hay en Todd

Todd no tiene 400 dashboards de tráfico: tiene **un dashboard "Global view"
con 12 páginas** (los otros ~400 son dashboards de plantillas importadas).
Orden de páginas, de lo más consultado a lo secundario:

| # | Página | Contenido |
| --- | --- | --- |
| 1 | EVENTOS RECIENTES | geomap, problems, gauge, clock |
| 2 | BASES | honeycomb |
| 3 | PROVEEDORES | 2 top-items (downlink/uplink) + honeycomb + 5 gráficos full-width (TASA, CABASE, SILICA, LAN-TOTAL, LAN-ETH-TRUNK1) |
| 4 | NODOS | 2 top-items + por nodo: gráfico de tráfico (46), CPU (13), gauges RAM/DISK (13) |
| 5 | VLAN POR NODO | 10 gráficos full-width, uno por nodo |
| 6 | CACHE/TV DIGITAL | 3 gráficos |
| 7 | ENLACE TODD-ARRECIFES | gráfico trunk + 8 items (CPU, memoria, uptime, pérdida ICMP, óptica Rx/Tx/temp/bias) + trunk inverso |
| 8 | TRAFICO OLT | 4 gráficos |
| 9 | TRAFICO DE BASES | 23 gráficos |
| 10 | OLT DZS STATUS | 19 gráficos + 2 items |
| 11 | MAQUINAS VIRTUALES | 2 top-hosts |
| 12 | USUARIOS DEDICADOS | 8 gráficos |

Patrón: los KPIs (top-items) y el estado (honeycomb/gauges) van arriba; los
gráficos de detalle, abajo y a todo el ancho. NODOS repite un bloque por nodo
(tráfico + CPU + RAM/DISK).

Ventajas: todo en un solo lugar, orden estable, los primero es lo que se mira.
Problemas: páginas larguísimas (20 gráficos en NODOS, 19 en OLT), todo carga
junto, no hay rollup ni semáforo para decidir dónde entrar.

## 2. Propuesta para nuestro stack (Grafana)

### Opción A (recomendada): hub + dashboards de detalle

- **Hub "Tráfico de Red"** (mantiene el uid `red-capacidad`): una pantalla sin
  series largas, con una tarjeta por dominio:
  - Proveedores: bps total, peor utilización, enlaces caídos.
  - Nodos: bps total, nodo con peor CPU/RAM/disco.
  - Enlaces: trunk in/out, pérdida, estado óptico.
  - OLTs: PONs/ONUs arriba, peor señal, CPU/temperatura.
  - WiFi/APs: clientes, throughput, APs caídos.
  - Switches: puertos up/down, errores/descartes.
  Cada tarjeta es un `stat`/`bargauge` con `links` al dashboard de detalle.
- **Dashboards de detalle** (uno por dominio, solo si el inventario lo tiene):
  `trafico-proveedores`, `trafico-nodos`, `trafico-vlan`, `trafico-enlaces`,
  `trafico-olt`, `trafico-wifi`, `trafico-switches`.
  - Mismos gráficos que hoy, agrupados por dominio y sin mezclar.
  - Link fijo "← Tráfico de Red" en la barra del dashboard.
- **Generación**: `gen_trafico.py` ya lee `trafico/<sitio>.yml`; se extiende
  para emitir hub + detalles desde el mismo inventario. El hub no necesita
  datos nuevos: reusa las consultas de tráfico que ya existen.
- Beneficios: carga rápida, entrada clara, drill-down y vuelta; se adapta a
  sitios chicos (solo genera los dominios presentes).
- Costo: más archivos generados y un nivel de navegación.

### Opción B: un solo dashboard con filas colapsables

Una fila "Resumen" arriba y una fila plegada por dominio. Menos archivos, pero
el JSON sigue creciendo y Grafana no descarga menos al abrir; editar un
dashboard de miles de líneas es incómodo. Descartada para sitios medianos.

### Recomendación

Opción A. Es la que más se parece a la idea original (general resumido →
detalle → volver) sin las páginas eternas de Todd.

## 3. Plan de acción

| # | Mejora | Prioridad | Esfuerzo | Depende de |
| --- | --- | --- | --- | --- |
| P1 | **Hecho 2026-12-03.** `check_all.sh` valida cada dashboard por `/api/dashboards/uid/<uid>` y compara el título (detecta provisión atrasada) | Alta | S | — |
| P2 | **Hecho 2026-12-03.** Compara dev:inodo del directorio host y del contenedor; si difieren, falla con la orden de recrear | Alta | S | — |
| P3 | **Hecho 2026-12-03.** Hub "Tráfico de Red" (`red-capacidad`) con 6 tarjetas + detalles `trafico-*` generados; link de vuelta en cada detalle | Alta | M/L | — |
| P4 | "VLAN por nodo" como detalle, alimentado por el mapper de VLANs | Media | M | `vlan_mapper.py` |
| P5 | Siembra del lab reproducible: backfill de logs sobre Loki vacío y opción de equipo caído simulado | Media | S | — |
| P6 | Logs: variable por equipo y consultas guardadas en Explore (D16) | Baja | S/M | — |
| P7 | Unificar el chequeo de "dashboards servidos" con títulos esperados (detectar títulos viejos por provisión atrasada) | Media | S | P1 |

P1 + P2 quedaron hechos (2026-12-03). Sigue P3 (hub + detalles de
tráfico); P4/P5/P6/P7 según prioridad del sitio.

## 4. Riesgos

- El número de dashboards generados crece; el inventario por sitio decide
  cuáles se crean (no generar detalles vacíos).
- Los links entre dashboards dependen de los uids: fijarlos en el generador y
  verificarlos en `check_all.sh`.
- Grafana no soporta "volver" nativo fuera del historial del navegador: el
  link "← Tráfico de Red" es explícito en cada detalle.
