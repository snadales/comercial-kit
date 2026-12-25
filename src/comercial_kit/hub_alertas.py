"""Envío de avisos críticos al canal central de notificaciones (K7), con el contrato v=1.

El kit no envía por su cuenta: cada servicio decide cuándo llamar a `enviar_critico`.
"""

import logging
import os
import time
from typing import Any, Optional

import requests

logger = logging.getLogger("comercial_kit.hub_alertas")

LARGO_TITULO, LARGO_MENSAJE, LARGO_CLAVE = 200, 3000, 200
ESPERA_S = 5
REINTENTOS = 2
PAUSA_S = 0.5


def _configuracion() -> Optional[tuple[str, str]]:
    """Dirección y clave de acceso del canal; `None` si falta alguna."""
    from comercial_kit.models import Parametro  # `models` se carga después que este módulo
    from comercial_kit.op_connect import resolve_op_reference

    valores = dict(
        Parametro.objects.filter(clave__in=("alertas.url", "alertas.token_ref")).values_list("clave", "valor")
    )
    url = valores.get("alertas.url", "").strip()
    referencia = valores.get("alertas.token_ref", "").strip()
    if not url or not referencia:
        logger.info("Canal de notificaciones sin configurar: el aviso no se envía")
        return None
    if not referencia.startswith("op://"):
        # No se repite lo escrito: podría ser el secreto
        logger.error("alertas.token_ref debe ser una referencia op://; el aviso no se envía")
        return None
    token = resolve_op_reference(referencia)
    return (url, token) if token else None


class HubAlertasAdapter:
    """Adaptador del canal central de notificaciones."""

    @classmethod
    def enviar_critico(
        cls,
        aviso: Any,
        titulo: str = "",
        mensaje: str = "",
        clave: str = "",
        enlace: str = "",
        estado: str = "abierto",
    ) -> bool:
        """Envía un aviso. `True`: el canal lo aceptó (2xx), no que haya llegado.

        Los textos que no se pasan salen del aviso. Con `estado="resuelto"` y la misma `clave`, el canal
        cierra el mensaje anterior. Nunca lanza excepciones ni bloquea la acción.
        """
        try:
            configuracion = _configuracion()
            if configuracion is None:
                return False
            url, token = configuracion
            cuerpo = {
                "v": 1,
                "perfil": aviso.origen,
                "evento": aviso.codigo,
                "severidad": aviso.nivel,
                "titulo": (titulo or f"{aviso.codigo} · {aviso.objeto or aviso.origen}")[:LARGO_TITULO],
                "mensaje": (mensaje or aviso.mensaje)[:LARGO_MENSAJE],
                "clave": (clave or f"{aviso.codigo}:{aviso.objeto or aviso.pk}")[:LARGO_CLAVE],
                "enlace": enlace or f"https://{os.environ.get('PUBLIC_HOST', 'localhost')}/",
                "estado": estado,
            }
            return cls._publicar(url, token, cuerpo)
        except Exception as error:
            logger.error("No se pudo enviar el aviso: %s", type(error).__name__)
            return False

    @staticmethod
    def _publicar(url: str, token: str, cuerpo: dict[str, Any]) -> bool:
        falla = ""
        for intento in range(1 + REINTENTOS):
            if intento:
                time.sleep(PAUSA_S)
            try:
                respuesta = requests.post(
                    url,
                    json=cuerpo,
                    headers={"X-Notif-Token": token},
                    timeout=ESPERA_S,
                    allow_redirects=False,  # la clave de acceso no viaja a otra dirección
                )
            except requests.RequestException as error:
                falla = type(error).__name__
                continue
            if 200 <= respuesta.status_code < 300:
                return True
            falla = f"respondió {respuesta.status_code}"
            if respuesta.status_code < 500:
                break
        logger.error("El canal no aceptó el aviso %s: %s", cuerpo["evento"], falla)
        return False
