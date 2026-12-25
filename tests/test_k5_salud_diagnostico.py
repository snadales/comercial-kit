"""Pruebas para K5: Endpoints /v1/salud, /v1/diagnostico y contrato /v1/simular."""

import threading
import time
from unittest import mock

import requests
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from comercial_kit import __version__ as KIT_VERSION
from comercial_kit import salud
from comercial_kit.models import Aviso, ConsumidorToken, Parametro

BIEN = {"estado": "ok", "ms": 5.0, "ultima_ok": "2026-12-25T10:00:00-03:00", "motivo": None}
MAL = {"estado": "caida", "ms": None, "ultima_ok": None, "motivo": "no responde"}


def fuentes_en_texto():
    return {"Precios": BIEN}


class ConFuentes:
    """Declara las fuentes de la prueba y parte siempre sin nada guardado."""

    def setUp(self):
        salud.olvidar_fuentes()
        self.addCleanup(salud.olvidar_fuentes)
        self.client = APIClient()
        self.llamadas = 0
        self.fuentes = {"Precios": BIEN, "Reglas": BIEN}
        ajustes = override_settings(HEALTH_CHECK_SOURCES_FN=self.consultar)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def consultar(self):
        self.llamadas += 1
        return self.fuentes

    def pasan(self, segundos):
        reloj = mock.patch("comercial_kit.salud.time.time", return_value=time.time() + segundos)
        reloj.start()
        self.addCleanup(reloj.stop)


class TestSalud(ConFuentes, TestCase):
    def test_todo_responde(self):
        resp = self.client.get("/v1/salud")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(set(resp.json()), {"estado", "bd", "version", "hora"})
        self.assertEqual((resp.json()["estado"], resp.json()["bd"]), ("ok", "ok"))

    def test_fuente_caida_se_ve_a_los_60_segundos_sin_pedir_el_diagnostico(self):
        self.assertEqual(self.client.get("/v1/salud").json()["estado"], "ok")
        self.fuentes = {"Precios": MAL, "Reglas": BIEN}
        self.pasan(60)
        resp = self.client.get("/v1/salud")
        self.assertEqual((resp.status_code, resp.json()["estado"]), (200, "degradado"))

    def test_cien_llamadas_consultan_una_vez(self):
        for _ in range(100):
            self.client.get("/v1/salud")
        self.assertEqual(self.llamadas, 1)

    def test_base_caida_da_503_sin_detalle(self):
        error = OperationalError('psycopg: connection to host "bd-interna" failed')
        with mock.patch("comercial_kit.views.connection") as conexion, self.assertLogs("comercial_kit.salud") as log:
            conexion.cursor.side_effect = error
            resp = self.client.get("/v1/salud", HTTP_AUTHORIZATION="Bearer cualquiera")
        self.assertEqual(resp.status_code, 503)
        self.assertEqual((resp.json()["estado"], resp.json()["bd"]), ("caido", "caida"))
        for palabra in ("psycopg", "host", "Traceback"):
            self.assertNotIn(palabra, resp.content.decode())
        self.assertIn("bd-interna", log.output[0])
        self.assertEqual(self.llamadas, 0)

    def test_sin_fuentes_declaradas(self):
        with override_settings(HEALTH_CHECK_SOURCES_FN=None):
            self.assertEqual(self.client.get("/v1/salud").json()["estado"], "ok")

    def test_funcion_declarada_en_texto(self):
        with override_settings(HEALTH_CHECK_SOURCES_FN=f"{__name__}.fuentes_en_texto"):
            self.assertEqual(salud.estado_fuentes(), {"Precios": BIEN})

    def test_funcion_que_falla_degrada_sin_detalle(self):
        def rota():
            raise RuntimeError("detalle interno")

        with override_settings(HEALTH_CHECK_SOURCES_FN=rota), self.assertLogs("comercial_kit.salud"):
            resp = self.client.get("/v1/salud")
        self.assertEqual((resp.status_code, resp.json()["estado"]), (200, "degradado"))
        self.assertNotIn("detalle interno", resp.content.decode())


class TestCacheDeFuentes(ConFuentes, SimpleTestCase):
    def test_conserva_la_ultima_vez_que_respondio(self):
        salud.estado_fuentes()
        self.fuentes = {"Precios": MAL}
        self.pasan(61)
        self.assertEqual(salud.estado_fuentes()["Precios"], MAL | {"ultima_ok": BIEN["ultima_ok"]})

    def _refresco_en_curso(self):
        """Deja un hilo consultando y devuelve cómo soltarlo."""
        entro, seguir = threading.Event(), threading.Event()

        def lenta():
            entro.set()
            seguir.wait(5)
            return self.consultar()

        ajustes = override_settings(HEALTH_CHECK_SOURCES_FN=lenta)
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        hilo = threading.Thread(target=salud.estado_fuentes)
        hilo.start()
        self.assertTrue(entro.wait(5))

        def soltar():
            seguir.set()
            hilo.join(5)

        self.addCleanup(soltar)
        return soltar

    def test_durante_un_refresco_las_demas_usan_el_valor_anterior(self):
        salud.estado_fuentes()
        self.pasan(61)
        self.fuentes = {"Precios": MAL}
        soltar = self._refresco_en_curso()
        self.assertEqual(salud.estado_fuentes()["Precios"], BIEN)
        soltar()
        self.assertEqual(self.llamadas, 2)
        self.assertEqual(salud.estado_fuentes()["Precios"]["estado"], "caida")

    def test_sin_valor_anterior_espera_al_refresco(self):
        soltar = self._refresco_en_curso()
        with mock.patch("comercial_kit.salud._dormir", side_effect=lambda s: soltar()):
            self.assertEqual(salud.estado_fuentes(), self.fuentes)
        self.assertEqual(self.llamadas, 1)

    def test_sin_valor_anterior_no_espera_para_siempre(self):
        self._refresco_en_curso()
        with mock.patch("comercial_kit.salud.TOPE_S", -0.5):
            self.assertEqual(salud.estado_fuentes()["fuentes"]["estado"], "caida")


class TestConsultarFuentes(SimpleTestCase):
    def consultar(self, responder, urls, **opciones):
        with mock.patch("comercial_kit.salud.requests.get", side_effect=responder) as self.get:
            return salud.consultar_fuentes(urls, **opciones)

    def test_cada_resultado(self):
        def responder(url, **_):
            if "cortada" in url:
                raise requests.ConnectionError("HTTPConnectionPool(host='interno')")
            if "rota" in url:
                raise RuntimeError("inesperado")
            return mock.Mock(status_code=200 if "bien" in url else 503)

        urls = {n: f"http://{n}/v1/salud" for n in ("bien", "falla", "cortada", "rota")} | {"vacia": ""}
        estados = self.consultar(responder, urls)
        self.assertEqual(estados["bien"]["estado"], "ok")
        self.assertIsNotNone(estados["bien"]["ultima_ok"])
        self.assertEqual({n: e["motivo"] for n, e in estados.items()}, {
            "bien": None,
            "falla": "respondió 503",
            "cortada": "no responde",
            "rota": "no se pudo comprobar",
            "vacia": "sin dirección",
        })
        self.assertFalse(self.get.call_args.kwargs["allow_redirects"])
        self.assertNotIn("headers", self.get.call_args.kwargs)

    def test_van_a_la_vez_y_con_un_tope_en_total(self):
        seguir = threading.Event()
        self.addCleanup(seguir.set)

        def responder(url, **_):
            if "lenta" in url:
                seguir.wait(5)
            return mock.Mock(status_code=200)

        inicio = time.monotonic()
        estados = self.consultar(responder, {"lenta1": "http://lenta", "lenta2": "http://lenta", "a": "http://a"}, tope=0.3)
        self.assertLess(time.monotonic() - inicio, 1)
        self.assertEqual([e["estado"] for e in estados.values()], ["caida", "caida", "ok"])
        self.assertEqual(estados["lenta1"]["motivo"], "no respondió en 0.3 s")

    def test_sin_direcciones_no_consulta(self):
        self.assertEqual(self.consultar(None, {"a": ""})["a"]["motivo"], "sin dirección")
        self.get.assert_not_called()


class TestDiagnostico(ConFuentes, TestCase):
    def pedir(self):
        _, token = ConsumidorToken.crear_token("lector", ConsumidorToken.ALCANCE_LECTURA)
        return self.client.get("/v1/diagnostico", HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_sin_identidad_da_401(self):
        self.assertEqual(self.client.get("/v1/diagnostico").status_code, 401)

    def test_con_token_lista_fuentes_y_avisos(self):
        Aviso.objects.create(
            origen="t", codigo="P1", objeto="SKU", mensaje="ver op://IA/x/y ya", nivel=Aviso.NIVEL_CRITICO
        )
        resp = self.pedir()
        self.assertEqual(resp.status_code, 200)
        datos = resp.json()
        self.assertEqual(datos["kit_version"], KIT_VERSION)
        self.assertEqual(datos["fuentes"], self.fuentes)
        self.assertEqual(datos["avisos_abiertos"], {"info": 0, "aviso": 0, "critico": 1})
        self.assertEqual(datos["ultimos_avisos_criticos"][0]["mensaje"], "ver [oculto] ya")
        self.assertNotIn("op://", resp.content.decode())

    def test_oculta_lo_sensible(self):
        for clave, valor in {
            "margen.objetivo": "0.25",
            "api.token": "abc-1",
            "api.Clave_x": "abc-2",
            "api.secreto": "abc-3",
            "api.password": "abc-4",
            "odoo.ref": "op://IA/item/campo",
            "odoo.nota": "usar op://IA/item/campo",
        }.items():
            Parametro.objects.create(clave=clave, valor=valor, tipo=Parametro.TIPO_STRING)
        resp = self.pedir()
        parametros = resp.json()["parametros_vigentes"]
        self.assertEqual(parametros.pop("margen.objetivo"), "0.25")
        self.assertEqual(set(parametros.values()), {"[oculto]"})
        self.assertNotIn("op://", resp.content.decode())
        self.assertNotIn("abc-", resp.content.decode())
