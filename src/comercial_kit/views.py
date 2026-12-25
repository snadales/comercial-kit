"""Vistas estándar K5 (/v1/salud, /v1/diagnostico, contrato /v1/simular)."""

import logging
import os
import re
import subprocess
from collections import Counter

from django.conf import settings
from django.db import connection
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer

from comercial_kit import __version__ as KIT_VERSION
from comercial_kit import salud
from comercial_kit.authentication import RequiereLectura
from comercial_kit.models import Aviso, Parametro

logger = logging.getLogger("comercial_kit.salud")

OCULTO = "[oculto]"
CLAVES_SENSIBLES = ("token", "clave", "secreto", "password")

RespuestaSalud = inline_serializer(
    name="Salud",
    fields={
        "estado": serializers.ChoiceField(choices=["ok", "degradado", "caido"]),
        "bd": serializers.ChoiceField(choices=["ok", "caida"]),
        "version": serializers.CharField(),
        "hora": serializers.DateTimeField(),
    },
)


class SaludView(APIView):
    """GET /v1/salud: abierta, sin detalle de errores (K5).

    `degradado` (una fuente no responde) sigue dando 200: reiniciar el contenedor no arregla otro servicio.
    """

    authentication_classes: list = []  # con la base caída no se puede comprobar un token
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Verificación de salud del servicio",
        description=(
            "`ok`: todo responde. `degradado`: una fuente externa no responde. `caido`: la base de datos no "
            "responde. El estado de las fuentes tiene 60 segundos de antigüedad como máximo."
        ),
        responses={
            200: OpenApiResponse(RespuestaSalud, description="Funciona (`ok` o `degradado`)"),
            503: OpenApiResponse(RespuestaSalud, description="La base de datos no responde (`caido`)"),
        },
    )
    def get(self, request):
        bd = self._base_responde()
        if not bd:
            estado = "caido"
        elif all(fuente.get("estado") == salud.OK for fuente in salud.estado_fuentes().values()):
            estado = "ok"
        else:
            estado = "degradado"
        return Response(
            {
                "estado": estado,
                "bd": "ok" if bd else "caida",
                "version": getattr(settings, "SERVICE_VERSION", "1.0.0"),
                "hora": timezone.localtime().isoformat(timespec="seconds"),
            },
            status=status.HTTP_200_OK if bd else status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    def _base_responde(self) -> bool:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1;")
                cursor.fetchone()
        except Exception as error:
            logger.error("Salud: la base no responde. %s", error)
            return False
        return True


def _parametros_visibles() -> dict:
    visibles = {}
    for p in Parametro.objects.all():
        sensible = any(palabra in p.clave.lower() for palabra in CLAVES_SENSIBLES) or "op://" in p.valor
        visibles[p.clave] = OCULTO if sensible else p.valor_casteado()
    return visibles


def _avisos_criticos() -> list[dict]:
    avisos = list(
        Aviso.objects.filter(nivel=Aviso.NIVEL_CRITICO)
        .order_by("-creado_en")[:5]
        .values("codigo", "objeto", "mensaje", "creado_en", "estado")
    )
    for aviso in avisos:
        aviso["mensaje"] = re.sub(r"op://\S+", OCULTO, aviso["mensaje"])
    return avisos


class DiagnosticoView(APIView):
    """GET /v1/diagnostico: versiones, fuentes, parámetros y avisos; pide token de lectura (K5)."""

    permission_classes = [RequiereLectura]

    @extend_schema(
        summary="Diagnóstico técnico del servicio",
        description="Versiones, commit, estado de las fuentes, parámetros sin secretos y avisos abiertos.",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        commit = os.environ.get("GIT_COMMIT", "")
        if not commit:
            try:
                commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL).decode().strip()
            except Exception:
                commit = "desconocido"
        abiertos = Counter(Aviso.objects.filter(estado=Aviso.ESTADO_ABIERTO).values_list("nivel", flat=True))
        return Response({
            "servicio": getattr(settings, "SERVICE_NAME", "comercial"),
            "version": getattr(settings, "SERVICE_VERSION", "1.0.0"),
            "commit": commit,
            "kit_version": KIT_VERSION,
            "public_host": os.environ.get("PUBLIC_HOST", "localhost"),
            "fuentes": salud.estado_fuentes(),
            "parametros_vigentes": _parametros_visibles(),
            "avisos_abiertos": {n: abiertos[n] for n in (Aviso.NIVEL_INFO, Aviso.NIVEL_AVISO, Aviso.NIVEL_CRITICO)},
            "ultimos_avisos_criticos": _avisos_criticos(),
        })


class ContratoSimularView(APIView):
    """Contrato base para el endpoint /v1/simular (K5).
    
    Los microservicios deben heredar de esta vista o implementar esta signatura.
    """

    @extend_schema(
        summary="Simular y explicar cálculo comercial paso a paso",
        parameters=[
            OpenApiParameter("sku", str, description="Código SKU del producto", required=True),
            OpenApiParameter("canal", str, description="Código del canal/marketplace", required=True),
            OpenApiParameter("pvp", int, description="PVP objetivo para cálculo directo (opcional)", required=False),
        ],
        responses={200: OpenApiResponse(description="Desglose matemático completo paso a paso")},
    )
    def get(self, request, *args, **kwargs):
        raise NotImplementedError("Cada microservicio debe implementar el cálculo de /v1/simular")

    def post(self, request, *args, **kwargs):
        return self.get(request, *args, **kwargs)
