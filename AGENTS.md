# zbx-in-docker — reglas para agentes

Este repo puede ser el **genérico** (público) o el **checkout de un cliente**
(privado, con `client/`). La regla es la misma en los dos: el código genérico
se corrige en el genérico.

## Contrato de capas

| Qué | Dónde vive | Cómo cambia |
| --- | --- | --- |
| Stack, scripts, docs, plantillas | rutas genéricas | merge desde `upstream/main` |
| Particularidades del sitio | `client/` | commit del cliente |
| Valores y secretos del sitio | `docker/.env` | no versionado |
| Inventarios (mapas, tráfico, servicios) | `client/` | generadores |

Si un sitio necesita algo distinto en un archivo genérico, **se parametriza**
(variable, `.env`, inventario o `client/`). Copiar la variante en el archivo
genérico rompe el merge siguiente.

## Antes de commitear

```bash
bash scripts/check_all.sh
```

En el genérico verifica además que **no haya datos de cliente** en el historial
(`scripts/auditar_pii_repo.py`). En un checkout de cliente verifica que **solo
difiera `client/`** del genérico (`scripts/revisar_drift.sh`); en ese caso
`check_all.sh` delega en `scripts/check_site.sh` (deriva + set del sitio +
generadores del sitio).

## Antes de pushear

Los mismos gates corren como `pre-push` si el clon los tiene instalados:

```bash
bash scripts/instalar_hooks.sh     # una vez por clon
```

- Push del genérico: falla si el historial contiene IPs privadas, dominios de
  cliente, suscriptores PPPoE o emails de contenido.
- Push de un cliente: falla si hay cambios fuera de `client/` (deriva).

## Nunca

- Datos de cliente (nombres, IPs, dominios, hostnames, sesiones) en el repo
  público.
- Reglas ni umbrales nuevos en un cliente: van al genérico.
- Historiales reescritos sin backup verificado (`docs/migracion-repo-cliente.md`).
