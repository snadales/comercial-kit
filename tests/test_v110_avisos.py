"""Pruebas de la versión 1.1.0: avisos únicos, cierre y envío al canal con un servidor falso local."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from comercial_kit import hub_alertas, op_connect
from comercial_kit.hub_alertas import HubAlertasAdapter
from comercial_kit.models import Aviso, Parametro

CLAVES = {"v", "perfil", "evento", "severidad", "titulo", "mensaje", "clave", "enlace", "estado"}
REF = "op://IA/canal_prueba/credential"


def registrar(datos=None, nivel=Aviso.NIVEL_AVISO, mensaje="Precio bajo el mínimo"):
    return Aviso.registrar("precios", "P1", "SKU-1", mensaje, nivel, {}, datos or {"precio": 1000})


class TestRegistrar(TestCase):
    def test_dos_veces_deja_una_fila(self):
        primero, cambio = registrar()
        self.assertEqual(cambio, "nuevo")
        segundo, cambio = registrar(mensaje="Texto nuevo")
        self.assertEqual((segundo.pk, cambio), (primero.pk, "sin_cambio"))
        aviso = Aviso.objects.get()
        self.assertEqual((aviso.veces, aviso.mensaje, len(aviso.huella)), (2, "Texto nuevo", 64))

    def test_subir_a_critico_reabre_y_vuelve_a_notificar(self):
        aviso, _ = registrar()
        Aviso.objects.filter(pk=aviso.pk).update(estado=Aviso.ESTADO_VISTO, notificado_en=aviso.creado_en)
        aviso, cambio = registrar(nivel=Aviso.NIVEL_CRITICO)
        self.assertEqual(cambio, "subio_nivel")
        self.assertEqual((aviso.estado, aviso.notificado_en), (Aviso.ESTADO_ABIERTO, None))

    def test_cerrado_a_mano_con_los_mismos_datos_se_silencia(self):
        aviso, _ = registrar()
        aviso.cerrar("seba", "Ya lo revisé")
        repetido, cambio = registrar()
        self.assertEqual((repetido.pk, cambio, Aviso.objects.count()), (aviso.pk, "silenciado", 1))

    def test_cerrado_a_mano_y_cambia_el_precio(self):
        registrar()[0].cerrar("seba", "Ya lo revisé")
        self.assertEqual(registrar({"precio": 900})[1], "nuevo")
        self.assertEqual(Aviso.objects.count(), 2)

    def test_cerrado_a_mano_y_sube_el_nivel(self):
        registrar()[0].cerrar("seba", "Ya lo revisé")
        self.assertEqual(registrar(nivel=Aviso.NIVEL_CRITICO)[1], "nuevo")

    def test_resuelto_que_vuelve_es_nuevo(self):
        registrar()
        self.assertTrue(Aviso.resolver("precios", "P1", "SKU-1"))
        self.assertFalse(Aviso.resolver("precios", "P1", "SKU-1"))
        cerrado = Aviso.objects.get()
        self.assertEqual((cerrado.estado, cerrado.cerrado_por), (Aviso.ESTADO_CERRADO, ""))
        self.assertIsNotNone(cerrado.cerrado_en)
        self.assertEqual(registrar()[1], "nuevo")

    def test_el_orden_de_los_datos_no_importa(self):
        aviso, _ = registrar({"a": 1, "b": 2})
        aviso.cerrar("seba", "Visto")
        self.assertEqual(registrar({"b": 2, "a": 1})[1], "silenciado")

    def test_adopta_un_aviso_abierto_anterior_a_la_huella(self):
        viejo = Aviso.objects.create(origen="precios", codigo="P1", objeto="SKU-1", mensaje="Viejo")
        aviso, cambio = registrar()
        self.assertEqual((aviso.pk, cambio), (viejo.pk, "sin_cambio"))
        self.assertTrue(aviso.huella)

    def test_la_base_impide_dos_abiertos_con_la_misma_huella(self):
        aviso, _ = registrar()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Aviso.objects.create(origen="precios", codigo="P1", mensaje="x", huella=aviso.huella)

    def test_si_otro_proceso_lo_crea_primero_no_falla(self):
        otro, _ = registrar()
        real = Aviso._abierto
        with patch.object(Aviso, "_abierto", side_effect=[None, real("precios", "P1", "SKU-1", otro.huella)]):
            aviso, cambio = registrar()
        self.assertEqual((aviso.pk, cambio, Aviso.objects.count()), (otro.pk, "sin_cambio", 1))


class TestCerrar(TestCase):
    def test_exige_motivo_y_usuario(self):
        aviso, _ = registrar()
        for usuario, motivo in (("seba", ""), ("seba", "   "), ("", "motivo"), ("seba", "x" * 301)):
            with self.assertRaises(ValidationError):
                aviso.cerrar(usuario, motivo)
        aviso.refresh_from_db()
        self.assertEqual(aviso.estado, Aviso.ESTADO_ABIERTO)

    def test_guarda_quien_cuando_y_por_que(self):
        aviso, _ = registrar()
        self.assertTrue(aviso.cerrar("seba", " Precio corregido "))
        aviso.refresh_from_db()
        self.assertEqual((aviso.cerrado_por, aviso.motivo_cierre), ("seba", "Precio corregido"))
        self.assertIsNotNone(aviso.cerrado_en)
        self.assertFalse(aviso.cerrar("otra", "Otro motivo"))
        aviso.refresh_from_db()
        self.assertEqual(aviso.cerrado_por, "seba")


class TestSaveNoEnvia(TestCase):
    def test_critico_sin_llamadas_de_red(self):
        with patch("requests.sessions.Session.request") as red, patch.object(
            HubAlertasAdapter, "enviar_critico"
        ) as envio:
            Aviso.objects.create(origen="precios", codigo="P1", mensaje="x", nivel=Aviso.NIVEL_CRITICO)
        red.assert_not_called()
        envio.assert_not_called()


class Canal(BaseHTTPRequestHandler):
    respuestas: list = []
    recibidos: list = []

    def do_POST(self):
        cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
        self.recibidos.append((json.loads(cuerpo), self.headers.get("X-Notif-Token")))
        estado = self.respuestas.pop(0)
        self.send_response(estado)
        if estado == 302:
            self.send_header("Location", "/otra")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


class TestEnvio(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.servidor = HTTPServer(("localhost", 0), Canal)
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()
        super().tearDownClass()

    def setUp(self):
        Canal.recibidos.clear()
        Parametro.set("alertas.url", f"http://localhost:{self.servidor.server_port}/entrada")
        Parametro.set("alertas.token_ref", REF)
        op_connect.set_mock_secret(REF, "valor-de-prueba")
        self.addCleanup(op_connect.clear_cache)
        pausa = patch.object(hub_alertas, "PAUSA_S", 0)
        pausa.start()
        self.addCleanup(pausa.stop)
        self.aviso, _ = registrar(nivel=Aviso.NIVEL_CRITICO)

    def enviar(self, *respuestas, **extra):
        Canal.respuestas[:] = respuestas
        return HubAlertasAdapter.enviar_critico(self.aviso, **extra)

    def test_202_es_aceptado_con_el_contrato_completo(self):
        self.assertIs(self.enviar(202), True)
        cuerpo, token = Canal.recibidos[0]
        self.assertEqual(set(cuerpo), CLAVES)
        self.assertEqual((cuerpo["v"], cuerpo["perfil"], cuerpo["evento"]), (1, "precios", "P1"))
        self.assertEqual((cuerpo["severidad"], cuerpo["estado"]), ("critico", "abierto"))
        self.assertEqual(token, "valor-de-prueba")
        self.assertNotIn("valor-de-prueba", json.dumps(cuerpo))

    def test_500_reintenta_dos_veces_con_la_misma_clave(self):
        self.assertIs(self.enviar(500, 500, 500), False)
        self.assertEqual(len(Canal.recibidos), 3)
        self.assertEqual(len({cuerpo["clave"] for cuerpo, _ in Canal.recibidos}), 1)

    def test_se_recupera_en_el_reintento(self):
        self.assertIs(self.enviar(503, 202), True)

    def test_4xx_y_redireccion_no_se_repiten(self):
        for estado in (400, 302):
            Canal.recibidos.clear()
            self.assertIs(self.enviar(estado), False)
            self.assertEqual(len(Canal.recibidos), 1)

    def test_recorta_textos_y_marca_resuelto(self):
        self.enviar(202, titulo="t" * 300, mensaje="m" * 4000, clave="P1:7", enlace="https://x.test/7", estado="resuelto")
        cuerpo = Canal.recibidos[0][0]
        self.assertEqual((len(cuerpo["titulo"]), len(cuerpo["mensaje"])), (200, 3000))
        self.assertEqual((cuerpo["clave"], cuerpo["estado"]), ("P1:7", "resuelto"))

    def test_sin_configurar_no_envia(self):
        for clave in ("alertas.url", "alertas.token_ref"):
            anterior = Parametro.objects.get(clave=clave).valor
            Parametro.set(clave, "")
            self.assertIs(self.enviar(), False)
            Parametro.set(clave, anterior)
        self.assertEqual(Canal.recibidos, [])

    def test_un_secreto_escrito_a_mano_no_se_usa_ni_se_registra(self):
        Parametro.set("alertas.token_ref", "secreto-en-claro")
        with self.assertLogs("comercial_kit.hub_alertas") as registro:
            self.assertIs(self.enviar(), False)
        self.assertNotIn("secreto-en-claro", " ".join(registro.output))
        self.assertEqual(Canal.recibidos, [])

    def test_error_de_red_no_lanza_ni_muestra_la_direccion(self):
        Parametro.set("alertas.url", "http://localhost:1/entrada")
        with self.assertLogs("comercial_kit.hub_alertas") as registro:
            self.assertIs(self.enviar(), False)
        self.assertNotIn("localhost", " ".join(registro.output))
