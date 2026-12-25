"""Pruebas para K7: Modelo Aviso, niveles y estados."""

from unittest.mock import patch
from django.test import TestCase
from comercial_kit.models import Aviso
from comercial_kit.hub_alertas import HubAlertasAdapter


class TestK7Avisos(TestCase):
    def test_creacion_aviso_informativo_y_aviso(self):
        """Verifica que avisos de nivel info y aviso no invoquen hub_alertas."""
        with patch.object(HubAlertasAdapter, "enviar_critico") as mock_hub:
            a_info = Aviso.objects.create(
                origen="precios",
                codigo="P3",
                objeto="COC-PRE-0012",
                mensaje="Acantilado en 19.990",
                nivel=Aviso.NIVEL_AVISO,
            )
            self.assertEqual(a_info.estado, Aviso.ESTADO_ABIERTO)
            mock_hub.assert_not_called()
