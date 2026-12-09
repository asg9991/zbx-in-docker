# Visualización de métricas en Grafana (hub de tráfico)

Criterio para elegir cada panel del hub "Tráfico de Red" y alternativas que se
pueden ofrecer a los clientes. Basado en la documentación de Grafana y en sus
guías de buenas prácticas (ver fuentes al final).

## 1. Regla de elección

Grafana recomienda elegir la visualización según la pregunta que responde el
panel:

| Pregunta | Panel | Por qué |
| --- | --- | --- |
| ¿Cómo cambia en el tiempo? | **Time series** | La visualización por defecto para series temporales |
| ¿Está bien ahora? | **Stat** (con sparkline opcional) | Un número grande + tendencia mínima |
| ¿Cuánto de un máximo? | **Gauge** | Valor contra un rango fijo (0-100 %) con umbrales |
| ¿Cómo se comparan muchos? | **Bar gauge** | Ranking horizontal de varias series |
| ¿Cuál es el problema? | **Table** | Detalle por fila, top-N, color por celda |
| ¿Distribución en el tiempo? | **Heatmap** | Magnitud en dos dimensiones |
| ¿Cambios de estado? | **State timeline / Status history** | Regiones discretas (up/down, ok/degradado) |
| ¿Proporción del total? | **Pie chart** | Parte/todo cuando importa la proporción |

La jerarquía visual importa: lo más importante arriba y a la izquierda, con
tamaño mayor. Los números clave primero; el detalle abajo.

## 2. Cómo quedó el hub

Cada dominio usa un panel distinto para que no todo sea barra y porcentaje,
pero el tipo se elige por la pregunta, no por variar:

| Tarjeta | Panel | Unidad | Serie |
| --- | --- | --- | --- |
| Proveedores (%) | Bar gauge | % de capacidad | Utilización por enlace WAN |
| Nodos y enlaces (Mbps) | Stat (baldosas) | Mbps de entrada | Tráfico por enlace de núcleo y borde |
| VLAN por nodo (Mbps) | Time series | Mbps de entrada | Una línea por VLAN y nodo |
| Switch Acceso (Mbps) | Bar gauge (nombres a la izquierda) | Mbps de entrada | Tráfico por puerto del switch |
| Servidores y voz (Mbps) | Time series | Mbps de entrada | Tendencia en el rango elegido, una línea por enlace |
| PON / OLT (%) | Gauge radial | % de utilización del PON | Uso del enlace, no cantidad de usuarios |
| WiFi (clientes) | Stat + sparkline | clientes (entero) | Clientes por radio |

Cada nombre de serie es **host + interfaz** (`Firewall WAN-A`,
`Servidor 1 eth0`, `OLT 0/1/1`, `AP Planta baja 2.4GHz`), no el nombre del
ítem (`Utilizacion LAN (%)`), que no decía de qué equipo era.

El nombre se resuelve con la función **`setAlias`** del plugin de Zabbix
(`functions` del target), no con overrides `byFrameRefID`: el plugin devuelve
un frame por consulta con el campo `Value`, y el override por refId terminaba
aplicando el nombre del primer target a todas las series. Con `setAlias` cada
frame llega al panel con su `displayNameFromDS` propio; los colores por tipo
se aplican por `byName` sobre esos nombres únicos.

### Capacidades

El dashboard *Capacidades* usa el mismo criterio: **gauge** para el estado
actual (valor contra 0-100 %, umbrales 70 % naranja / 85 % rojo) y **time
series** para la tendencia, con una serie por equipo. La ventana la manda el
selector de tiempo del dashboard: no se escribe en el título. Las series se
nombran con `setAlias($__zbx_host)`, que el plugin resuelve por host (la
consulta es de grupo, no de un host fijo).

## 3. Color por tipo de equipo

Paleta estable (base Okabe-Ito, apta para daltonismo) aplicada a las series de
barras y líneas:

| Tipo | Color | Tipo | Color |
| --- | --- | --- | --- |
| firewall | `#D55E00` | onu | `#E69F00` |
| router | `#8E44AD` | server | `#7F8C8D` |
| switch | `#0072B2` | pbx | `#B8860B` |
| olt | `#009E73` | ups | `#A0522D` |
| ap | `#56B4E9` | | |

En las baldosas y agujas manda el **umbral** (verde/naranja/rojo), porque ahí
lo importante es si el enlace está saturado. El color por tipo se usa donde
hay varias series compitiendo (barras y líneas). El nombre siempre acompaña al
color: no se depende solo del color.

## 4. Alternativas para ofrecer

| Visual | Cuándo conviene | Costo |
| --- | --- | --- |
| Stat con sparkline | KPI con tendencia (clientes, bps totales) | Bajo |
| Gauge radial | Capacidad de un recurso acotado (PON, CPU, disco) | Bajo |
| Bar gauge | Comparar enlaces/puertos de un vistazo | Bajo |
| Time series | Tendencias y picos; el panel rey para tráfico | Bajo |
| Table top-N con color | "¿Cuál es el peor enlace?" con nombre y valor | Medio (transformaciones) |
| Heatmap | Utilización por hora del día / distribución de latencia | Medio |
| State timeline | Estado up/down o semáforo por enlace en el tiempo | Medio (mapear umbrales a estados) |
| Pie / donut | Reparto de tráfico por proveedor o tipo | Bajo (requiere reducir series) |
| Canvas / node graph | Topología clicable (ya se usa en los mapas) | Alto |
| Geomap | Equipos distribuidos geográficamente, color por severidad y clic al detalle | Alto |

Las que hoy no están en el hub (table, heatmap, state timeline, pie) quedan
como alternativas por sitio: se agregan cuando el cliente pide ese ángulo, no
por defecto.

## 5. Optimizaciones

- **Menos paneles, menos consultas.** Consolidar series en un panel en vez de
  un panel por equipo (Grafana: "consolidate panels where possible").
- **Refresco acorde al dato.** El hub refresca cada 1 min; el simulador emite
  cada 10 s. No hace falta 5 s y castiga al backend.
- **Rango por defecto corto.** 6 h en el hub y los detalles; 24 h solo para
  tendencias. Los rangos largos procesan más datos.
- **Unidades y umbrales siempre.** Un `%` sin umbral o un número sin unidad
  da falsa sensación de salud.
- **Link, no duplicar.** El hub resume y linkea al detalle (ya implementado);
  no se repiten los gráficos en dos dashboards.
- **No apilar por defecto.** El stacking oculta picos; se usa solo si el total
  es lo que importa.
- **Leyendas con último valor y orden.** `calcs: lastNotNull` y orden por
  último valor para que el peor quede arriba.
- **Descripción del panel.** Cada panel lleva `description` (se ve en el "i").
- **Variables y repetición** (siguiente paso): una variable de sitio/equipo
  evita 50 dashboards casi iguales; repetir filas por host escala sin copiar.
- **maxDataPoints / intervalo mínimo** en series largas para no traer puntos
  de más.

No aplican en este stack (Zabbix como fuente): reglas de grabación y caché de
consultas de Prometheus/Loki.

## 6. Fuentes

- Grafana, *Visualizations*: https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/
- Grafana, *Dashboard best practices*: https://grafana.com/docs/grafana-cloud/learn-and-build/visualizations/dashboards/build-dashboards/best-practices
- Grafana Labs, *Getting started: best practices to design your first dashboard* (2024): https://grafana.com/blog/getting-started-with-grafana-best-practices-to-design-your-first-dashboard
- Grafana Labs, *Tips for optimizing query performance* (2026): https://grafana.com/blog/grafana-dashboards-tips-for-optimizing-query-performance
- Devgains, *Grafana Dashboards Explained: Panels, Queries, Variables* (2026): https://devgains.com/articles/grafana-dashboards-explained-panels-queries-variables
- Okabe & Ito, paleta segura para daltonismo: https://jfly.uni-koeln.de/color/
