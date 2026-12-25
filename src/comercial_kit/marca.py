"""Marca visual elegida por el servicio (`COMERCIAL_KIT_MARCA` en settings.py)."""

from django.conf import settings
from django.core.checks import Error, register

AGORA = "agora"
MARCAS = ("", AGORA)


def marca() -> str:
    """«agora», o texto vacío para el tema Nocturno de siempre."""
    return getattr(settings, "COMERCIAL_KIT_MARCA", "") or ""


def es_agora() -> bool:
    return marca() == AGORA


@register()
def comprobar_marca(app_configs, **kwargs):
    if marca() in MARCAS:
        return []
    return [Error(f"COMERCIAL_KIT_MARCA no admite {marca()!r}. Usa 'agora' o quítalo.", id="comercial_kit.E001")]
