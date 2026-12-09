# Manifiesto de dashboards

El ADR 0001 (§D4, §10) exige registrar el origen de cada dashboard curado.
Un dashboard propio no tiene ID ni revisión de grafana.com: se registra como
local y su revisión es el commit del repo.

Dos sets, unidos por el provisioning de Grafana:

- **Genérico** (`docker/observability/grafana/dashboards/`): site-agnostic; llega
  por merge desde `upstream/main`.
- **Del sitio** (lab: `dashboards-lab/`; cliente:
  `client/docker/observability/grafana/dashboards/`): generado con los datos
  del sitio.

El árbol define la carpeta (`foldersFromFilesStructure: true`). La **audiencia**
sale de las etiquetas: `cliente`, `tecnico` o `mapa` (+ `nav`). Los dashboards
de drill-down no llevan `nav` y no se listan.

| Set | Carpeta | UID | Título | Audiencia | Origen |
| --- | --- | --- | --- | --- | --- |
| Genérico | Cliente | `capacidades` | Capacidades | cliente | Local (genérico) |
| Genérico | Tecnico | `tecnico-observabilidad` | Logs | tecnico | Local (genérico) |
| Genérico | Tecnico | `problemas` | Problemas | tecnico | Local (genérico) |
| Genérico | Tecnico | `salud-monitoreo` | Eventos | tecnico | Local (genérico) |
| Genérico | Tecnico | `equipo` | Equipo (drill-down) | — (no listado) | Local (genérico) |
| Sitio | Cliente | `estado-servicio` | Estado de la Red | cliente | Generado (`gen_servicios.py`) |
| Sitio | Cliente | `red-capacidad` | Tráfico de Red | cliente | Generado (`gen_trafico.py`) |
| Sitio | Cliente | `trafico-proveedores` | Tráfico - Proveedores | — (drill-down) | Generado (`gen_trafico.py`) |
| Sitio | Cliente | `trafico-nucleo` | Tráfico - Nodos y enlaces | — (drill-down) | Generado (`gen_trafico.py`) |
| Sitio | Cliente | `trafico-vlan` | Tráfico - VLAN por nodo | — (drill-down) | Generado (`gen_trafico.py`) |
| Sitio | Cliente | `trafico-acceso` | Tráfico - Acceso | — (drill-down) | Generado (`gen_trafico.py`) |
| Sitio | Cliente | `trafico-servicios` | Tráfico - Servidores y voz | — (drill-down) | Generado (`gen_trafico.py`) |
| Sitio | Cliente | `trafico-pon` | Tráfico - PON / OLT | — (drill-down) | Generado (`gen_trafico.py`) |
| Sitio | Cliente | `trafico-wifi` | Tráfico - WiFi | — (drill-down) | Generado (`gen_trafico.py`) |
| Sitio | Tecnico | `mapa-geo` | Geomap | mapa | Local (sitio: centro/coords) |
| Sitio | Tecnico | `mapa-<slug>` | General / Servidores / ... | mapa | Generado (`gen_map.py`) |

`Estado de la Red` se genera combinando los semáforos de `servicios.yml` con
los paneles fijos de `../panels/red-salud.json`. `Tráfico de Red` es un hub:
una tarjeta por dominio que enlaza a los dashboards `trafico-*` (ocultos del
menú; se abren desde el hub y tienen link de vuelta).

Reglas:

- Ningún dashboard descargado de grafana.com: todos son propios o generados.
- `allowUiUpdates: false`: la UI no edita lo que se versiona.
- `disableDeletion: false`: si un dashboard se quita del repo, provisioning lo
  borra.
- Cambiar un dashboard es un cambio de código: JSON en el repo, no en la DB.
- El set del sitio no vive en `docker/observability/...`: va en `client/` (o en
  `dashboards-lab/` para el lab), así el merge del genérico no choca y el gate
  de deriva sigue valiendo.
