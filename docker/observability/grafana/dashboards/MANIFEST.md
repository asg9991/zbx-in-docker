# Manifiesto de dashboards

El ADR 0001 (§D4, §10) exige registrar el origen de cada dashboard curado.
Un dashboard propio no tiene ID ni revisión de grafana.com: se registra como
local y su revisión es el commit del repo.

El árbol define la carpeta (`foldersFromFilesStructure: true`). La **audiencia**
sale de las etiquetas: `cliente`, `tecnico` o `mapa` (+ `nav`). Los dashboards
de drill-down no llevan `nav` y no se listan.

| Carpeta | UID | Título | Audiencia | Origen |
| --- | --- | --- | --- | --- |
| Cliente | `estado-servicio` | Estado de la Red | cliente | Generado (`gen_servicios.py`) |
| Cliente | `red-capacidad` | Tráfico de Red | cliente | Generado (`gen_trafico.py`) |
| Cliente | `trafico-proveedores` | Tráfico - Proveedores | — (drill-down) | Generado (`gen_trafico.py`) |
| Cliente | `trafico-nucleo` | Tráfico - Nodos y enlaces | — (drill-down) | Generado (`gen_trafico.py`) |
| Cliente | `trafico-vlan` | Tráfico - VLAN por nodo | — (drill-down) | Generado (`gen_trafico.py`) |
| Cliente | `trafico-acceso` | Tráfico - Acceso | — (drill-down) | Generado (`gen_trafico.py`) |
| Cliente | `trafico-servicios` | Tráfico - Servidores y voz | — (drill-down) | Generado (`gen_trafico.py`) |
| Cliente | `trafico-pon` | Tráfico - PON / OLT | — (drill-down) | Generado (`gen_trafico.py`) |
| Cliente | `trafico-wifi` | Tráfico - WiFi | — (drill-down) | Generado (`gen_trafico.py`) |
| Cliente | `capacidades` | Capacidades | cliente | Local |
| Tecnico | `tecnico-observabilidad` | Logs | tecnico | Local |
| Tecnico | `problemas` | Problemas | tecnico | Local |
| Tecnico | `salud-monitoreo` | Eventos | tecnico | Local |
| Tecnico | `mapa-lab` | General | mapa | Generado (`gen_map.py`) |
| Tecnico | `mapa-access-point` | Access Point | mapa | Generado (`gen_map.py`) |
| Tecnico | `mapa-servidores` | Servidores | mapa | Generado (`gen_map.py`) |
| Tecnico | `equipo` | Equipo (drill-down) | — (no listado) | Local |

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
