# Migrar el repo de un cliente (sanitización + re-clonado)

Procedimiento para dejar el checkout de **un** cliente sobre el repo limpio,
sin caídas y con rollback. Se hace de a **un cliente por vez**: si algo sale
mal, el problema está en un solo lugar.

> Reglas que no se negocian:
> - Los repos de cliente **no se clonan en la laptop**: se opera en el servidor
>   (`/opt/monitoring/zbx-in-docker`). El push va por bundle (deploy keys
>   read-only; ver `ops/docs/repos-clientes.md`).
> - Modificar el servidor requiere autorización explícita para esa operación.
> - Backup verificado **antes** de tocar nada. Sin backup no se empieza.
> - La ventana de corte es la del reinicio de contenedores, no la del git.

## 0. Diagnóstico (read-only)

En el servidor del cliente, dentro del checkout:

```bash
git status --short          # ¿hay cambios locales sin commitear?
git branch --show-current   # rama efectivamente desplegada
git log --oneline -3
du -sh .git client docker/.env 2>/dev/null

# ¿Qué datos de cliente hay en el historial?
python3 scripts/auditar_pii_repo.py --nombres /tmp/nombres-sitio.txt
```

`auditar_pii_repo.py` sale **0 = limpio**, **1 = con hallazgos**. Si el script
no existe en el checkout viejo, copiarlo desde el repo genérico.

Anotar: rama desplegada, si hay cambios locales, y el resultado de la auditoría.

## 1. Backup (obligatorio, verificado)

Parar el stack **no** es necesario para el backup. Copiar todo menos los
volúmenes (que son grandes y no los toca el git):

```bash
S=/opt/monitoring
F="$S/bkp-pre-migracion-$(date +%Y%m%d-%H%M).tar.gz"
sudo tar czf "$F" \
  --exclude='data' --exclude='.git/objects/pack' \
  -C "$S" zbx-in-docker

# verificar que el backup se puede leer y tiene lo crítico
sudo tar tzf "$F" | wc -l
sudo tar tzf "$F" | grep -E 'docker/\.env$|client/|docker-compose\.yml$'
```

Los elementos que **deben** aparecer: `docker/.env`, `client/` y los compose.
Si falta alguno, no seguir.

## 2. Elegir el camino

| Situación | Camino |
| --- | --- |
| El historial del cliente tiene valor (trackers, runbooks, decisiones) | **A**: sanitizar el historial de su repo |
| El historial es casi todo merge del genérico | **B**: recrear desde el genérico limpio |

En ambos casos el resultado final es el mismo: un checkout con historial limpio
y el contenido del sitio intacto (`client/`, `.env`, certificados).

### Camino A — sanitizar el repo del cliente

Mismas dos pasadas que se usaron en el genérico, con los mapas del sitio:

1. Generar la lista de nombres y suscriptores **del repo del cliente**
   (`auditar_pii_repo.py --top 200` da la muestra; los nombres reales se
   confirman con el responsable del sitio).
2. Reglas: nombres → `Sitio-X`, suscriptores → `suscriptor-NNNN`, IPs privadas
   → `10.0.0.N` (con lookarounds, para no romper OIDs), dominios `.com.ar` →
   `ejemplo.com`.
3. `git filter-repo --blob-callback` (suscriptores) y luego
   `--replace-text/--replace-message/--filename-callback/--refname-callback`.
4. `python3 scripts/auditar_pii_repo.py` → debe salir **LIMPIO**.
5. Push por bundle al repo privado (procedimiento de `repos-clientes.md`).

### Camino B — recrear desde el genérico limpio

```bash
S=/opt/monitoring
git clone git@github.com:asg9991/zbx-in-docker-new.git "$S/zbx-nuevo"
cd "$S/zbx-nuevo"
# restaurar lo del sitio desde el backup o desde el checkout viejo
cp -a "$S/zbx-in-docker/client" .
cp -a "$S/zbx-in-docker/docker/.env" docker/
git add client docker/.env    # .env va al repo privado del cliente, no al genérico
git commit -m "chore(cliente): contenido del sitio sobre base sanitizada"
```

> `docker/.env` contiene secretos: vive en el repo **privado** del cliente.
> Nunca se copia al genérico.

## 3. Verificación antes del corte

Con el árbol nuevo, **sin tocar los contenedores que están corriendo**:

```bash
cd "$S/zbx-nuevo"
python3 scripts/auditar_pii_repo.py            # LIMPIO
python3 -m unittest tests.test_observabilidad  # si la rama trae observabilidad
docker compose -f docker/docker-compose.yml -f docker/docker-compose.observability.yml \
  --profile observability config --quiet       # sintaxis + .env completo
```

Si algo falla: no se hace el corte. Se corrige en `zbx-nuevo`.

## 4. Corte y rollback

```bash
S=/opt/monitoring
cd "$S"
mv zbx-in-docker zbx-viejo
mv zbx-nuevo zbx-in-docker
cd zbx-in-docker

# los mounts usan rutas relativas al .env: mismo path, contenedores intactos
cd docker && docker compose -f docker-compose.yml \
  -f docker-compose.observability.yml --profile observability up -d
```

Verificar en el sitio (5 minutos):

```bash
docker ps --format '{{.Names}}\t{{.Status}}' | grep zbx-
bash scripts/check_all.sh        # TODO OK
# dashboard del cliente: Estado de servicios, Estado de la Red, Tráfico
python3 scripts/digest.py --check
```

**Rollback** (mismo tiempo que el corte):

```bash
cd /opt/monitoring
mv zbx-in-docker zbx-fallido
mv zbx-viejo zbx-in-docker
cd zbx-in-docker/docker && docker compose up -d
```

## 5. Cierre

- [ ] Auditoría del checkout nuevo: `LIMPIO`.
- [ ] `check_all.sh` en `TODO OK` y los dashboards responden.
- [ ] `docker/.env` y `client/` presentes y con los valores del sitio.
- [ ] Backup del paso 1 guardado (no se borra hasta el cierre del cliente).
- [ ] `zbx-viejo` borrado **después** de 7 días sin incidentes.
- [ ] Anotado en el repo del cliente: rama, commit desplegado, fecha y quién.

## 6. Lo que este procedimiento NO resuelve

- **Backups históricos** del servidor (`bkp-*`): contienen los mismos datos.
  Se revisan aparte; el backup del paso 1 es el que se conserva.
- **La PII en el repo público viejo**: se elimina recién cuando se borra ese
  repo en GitHub.
- **Rotación de credenciales**: no aplica (no se filtraron credenciales).
