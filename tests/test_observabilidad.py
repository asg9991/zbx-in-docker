"""Invariantes estáticos de la capa de observabilidad.

No necesita el stack levantado (salvo el bloque de compose, que usa `docker
compose config`). Lo corre `scripts/check_all.sh` (lab) y `check_site.sh`.

    python3 -m unittest tests.test_observabilidad -v
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import sys
import unittest
from unittest import mock

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
GENERICOS = ROOT / "docker/observability/grafana/dashboards"
GENERADOS = ROOT / "docker/observability/grafana/dashboards-lab"
CLIENTE = GENERICOS / "Cliente"
PROHIBIDO = [re.compile(p) for p in (r"\$grupo", r"Lab/Simulados", r"172\.28\.")]
SERVICIOS = ("rsyslog", "rsyslog-retention", "loki", "alloy", "grafana")

# Set genérico (site-agnostic) y set del lab (generado). Un cliente reemplaza
# el segundo con client/docker/observability/grafana/dashboards.
UID_GENERICOS = {
    "capacidades", "tecnico-observabilidad", "problemas", "salud-monitoreo",
    "equipo",
}
UID_GENERADOS = {
    "estado-servicio", "red-capacidad",
    "trafico-acceso", "trafico-nucleo", "trafico-pon", "trafico-proveedores",
    "trafico-servicios", "trafico-vlan", "trafico-wifi",
    "mapa-geo", "mapa-lab", "mapa-servidores",
}


def a_bytes(valor):
    """compose config puede devolver bytes (int) o el literal ("512m")."""
    if isinstance(valor, int):
        return valor
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kmg]?)i?b?\s*", str(valor).lower())
    if not m:
        raise ValueError(f"tamaño no reconocido: {valor!r}")
    num, unidad = float(m.group(1)), m.group(2)
    return int(num * {"": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[unidad])


def targets(paneles):
    for p in paneles:
        yield from p.get("targets", [])
        yield from targets(p.get("panels", []))


def compose_services():
    # Proyecto temporal: compose exige un .env (los servicios lo declaran con
    # env_file) y el repo no versiona secretos. Con valores dummy el test corre
    # en cualquier clone, sin el .env del sitio.
    if not shutil.which("docker"):
        raise unittest.SkipTest("docker no disponible")
    with tempfile.TemporaryDirectory() as tmp:
        pathlib.Path(tmp, ".env").write_text(
            "GF_ADMIN_PASSWORD=dummy\nTZ=UTC\nPOSTGRES_DB=zabbix\n"
            "POSTGRES_USER=zabbix\nPOSTGRES_PASSWORD=dummy\n")
        out = subprocess.check_output(
            ["docker", "compose", "--project-directory", tmp,
             "-f", str(ROOT / "docker/docker-compose.yml"),
             "-f", str(ROOT / "docker/docker-compose.observability.yml"),
             "--profile", "observability", "config", "--format", "json"],
            text=True, stderr=subprocess.DEVNULL)
    return json.loads(out)["services"]


class DashboardsDeCliente(unittest.TestCase):
    def test_sin_valores_de_sitio(self):
        for f in sorted(CLIENTE.glob("*.json")):
            texto = f.read_text()
            for rx in PROHIBIDO:
                self.assertIsNone(rx.search(texto),
                                  f"{f.name} contiene {rx.pattern}")

    def test_capacidades_es_generico(self):
        d = json.loads((CLIENTE / "capacidades.json").read_text())
        self.assertEqual(d["templating"]["list"], [])
        filtros = {t["group"]["filter"] for t in targets(d["panels"])
                   if isinstance(t.get("group"), dict)}
        self.assertEqual(filtros, {"/.*/"})


class SetsDeDashboards(unittest.TestCase):
    def uids(self, base):
        return {json.loads(f.read_text())["uid"] for f in sorted(base.rglob("*.json"))}

    def test_genericos(self):
        self.assertEqual(self.uids(GENERICOS), UID_GENERICOS)

    def test_generados_en_lab(self):
        self.assertEqual(self.uids(GENERADOS), UID_GENERADOS)


class ProvisioningDeDashboards(unittest.TestCase):
    def test_dos_providers(self):
        cfg = yaml.safe_load((
            ROOT / "docker/observability/grafana/provisioning/dashboards/dashboards.yml"
        ).read_text())
        paths = {p["options"]["path"] for p in cfg["providers"]}
        self.assertEqual(
            paths, {"/var/lib/grafana/dashboards", "/var/lib/grafana/dashboards-site"})


class ProvisioningDeDatasources(unittest.TestCase):
    def test_secretos_se_recrean_para_tomar_la_rotacion(self):
        cfg = yaml.safe_load((
            ROOT / "docker/observability/grafana/provisioning/datasources/datasources.yml"
        ).read_text())
        borrados = {d["name"] for d in cfg.get("deleteDatasources", [])}
        con_secretos = {
            d["name"] for d in cfg["datasources"] if d.get("secureJsonData")
        }
        self.assertEqual(
            con_secretos - borrados, set(),
            "los datasources con secureJsonData deben recrearse al rotar credenciales")


class MontajesDeDashboards(unittest.TestCase):
    def test_dos_sets(self):
        svc = compose_services()
        targets_ = {v.get("target") for v in svc["grafana"].get("volumes", [])
                    if isinstance(v, dict)}
        self.assertIn("/var/lib/grafana/dashboards", targets_)
        self.assertIn("/var/lib/grafana/dashboards-site", targets_)


class GeneradoresDelLab(unittest.TestCase):
    def check(self, *args):
        return subprocess.run([sys.executable, *args], cwd=ROOT,
                              capture_output=True).returncode

    def test_trafico(self):
        self.assertEqual(self.check("scripts/gen_trafico.py", "--check"), 0)

    def test_mapas(self):
        self.assertEqual(self.check("scripts/gen_map.py", "--check"), 0)


class GeneradoresDeSitio(unittest.TestCase):
    """Los generadores aceptan los datos reales de un sitio, no solo el lab."""

    def gen(self, *args):
        return subprocess.run([sys.executable, *args], cwd=ROOT,
                              capture_output=True, text=True)

    def test_trafico_con_items_reales_y_bps(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv = pathlib.Path(tmp, "trafico")
            out = pathlib.Path(tmp, "dash")
            inv.mkdir()
            (inv / "sitio.yml").write_text(
                "slug: sitio\nuid: red-capacidad\ntitle: Trafico de Red\n"
                "unit: bps\nsimulated: false\ndevices:\n"
                "  - host: host1\n    label: Router\n    kind: router\n"
                "    interfaces:\n"
                "      - ifname: X0\n        section: nucleo\n        role: uplink\n"
                "        capacity: 1000\n"
                "        item_in: 'Interface X0(ALIAS): Bits received'\n"
                "        item_out: 'Interface X0(ALIAS): Bits sent'\n")
            r = self.gen("scripts/gen_trafico.py", "--inventario", str(inv),
                         "--salida", str(out))
            self.assertEqual(r.returncode, 0, r.stderr)
            d = json.loads((out / "Cliente/trafico-nucleo.json").read_text())
            panel = next(p for p in d["panels"] if p.get("targets"))
            self.assertEqual(panel["fieldConfig"]["defaults"]["unit"], "bps")
            self.assertTrue(panel["description"].startswith("Enlace."))
            filtros = [t["item"]["filter"] for t in panel["targets"]]
            self.assertTrue(any("Interface X0" in f for f in filtros), filtros)
            tope = panel["fieldConfig"]["defaults"]["thresholds"]["steps"][-1]
            self.assertAlmostEqual(tope["value"], 950_000_000.0)

    def test_mapa_con_nodos_sin_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp = pathlib.Path(tmp, "maps")
            out = pathlib.Path(tmp, "dash")
            mp.mkdir()
            (mp / "sitio.yml").write_text(
                "slug: sitio\nname: sitio\ntitle: General\ntrafico: false\n"
                "nodes:\n"
                "  - {name: a, label: A, hostid: '1', level: 0}\n"
                "  - {name: b, label: B, hostless: true, level: 0}\n"
                "edges:\n  - [a, b]\n")
            r = self.gen("scripts/gen_map.py", "--mapas", str(mp),
                         "--salida", str(out))
            self.assertEqual(r.returncode, 0, r.stderr)
            d = json.loads((out / "Tecnico/mapa-sitio.json").read_text())
            self.assertEqual(len(d["panels"][0]["targets"]), 1)
            elementos = {e["name"]: e
                         for e in d["panels"][0]["options"]["root"]["elements"]}
            self.assertEqual(elementos["st_b"]["config"]["text"]["fixed"],
                             "sin monitoreo")
            self.assertEqual(elementos["tr_b"]["config"]["text"]["fixed"], "—")
            self.assertEqual(elementos["st_a"]["config"]["text"]["field"], "s_0")
            hostids = json.loads(
                d["panels"][1]["targets"][0]["url_options"]["data"]
            )["params"]["hostids"]
            self.assertEqual(hostids, ["1"])


class ApiUrlDelSitio(unittest.TestCase):
    """La URL de la API sale del entorno o del docker/.env del sitio."""

    def modulos(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        try:
            import gen_servicios
            import gen_map
        finally:
            sys.path.pop(0)
        return gen_servicios, gen_map

    def test_entorno_gana_al_env(self):
        gs, gm = self.modulos()
        with mock.patch.dict(os.environ, {"ZBX_API_URL": "http://api.test/"},
                             clear=False):
            self.assertEqual(gs.api_url(), "http://api.test/")
            self.assertEqual(gm._api_url(), "http://api.test/")

    def test_lee_docker_env_del_sitio(self):
        gs, gm = self.modulos()
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp, "docker")
            d.mkdir()
            (d / ".env").write_text("ZBX_API_URL=http://file.test/\n")
            viejos = (gs.ROOT, gm.ROOT)
            gs.ROOT = gm.ROOT = pathlib.Path(tmp)
            try:
                with mock.patch.dict(os.environ, {}, clear=True):
                    self.assertEqual(gs.api_url(), "http://file.test/")
                    self.assertEqual(gm._api_url(), "http://file.test/")
            finally:
                gs.ROOT, gm.ROOT = viejos


class LimitesDeMemoria(unittest.TestCase):
    def config(self):
        return compose_services()

    def test_todos_tienen_mem_limit(self):
        svc = self.config()
        for n in SERVICIOS:
            self.assertTrue(svc.get(n, {}).get("mem_limit"),
                            f"{n} sin mem_limit")

    def test_gomemlimit_por_debajo_del_tope(self):
        svc = self.config()
        self.assertEqual(svc["loki"]["environment"]["GOMEMLIMIT"], "400MiB")
        ratio = 400 * 1024 * 1024 / a_bytes(svc["loki"]["mem_limit"])
        self.assertTrue(0.5 <= ratio <= 0.9, f"ratio inseguro: {ratio:.2f}")


class MedirVolumenArgumentos(unittest.TestCase):
    def rc(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts/medir_volumen.py"), *args],
                              capture_output=True).returncode

    def test_rechaza_dias_invalido(self):
        self.assertEqual(self.rc("--dias", "0"), 2)
        self.assertEqual(self.rc("--dias", "abc"), 2)

    def test_rechaza_factor_invalido(self):
        self.assertEqual(self.rc("--factor", "-1"), 2)
        self.assertEqual(self.rc("--factor", "0"), 2)


if __name__ == "__main__":
    unittest.main()
