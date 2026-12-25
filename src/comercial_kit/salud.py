"""Estado de las fuentes externas para `/v1/salud` y `/v1/diagnostico` (K5).

El servicio declara `HEALTH_CHECK_SOURCES_FN` (función o su ruta en texto), que devuelve
`{nombre: {estado, ms, ultima_ok, motivo}}`. Lo normal es que llame a `consultar_fuentes`.

El resultado se guarda 60 s en la caché de Django que indique `HEALTH_CHECK_CACHE` (por defecto,
`default`). La caché en memoria es de cada proceso: un servicio con varios procesos debe indicar una
compartida, o cada proceso consultará las fuentes por su cuenta.
"""

import logging
import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, Mapping

import requests
from django.conf import settings
from django.core.cache import caches
from django.utils import timezone
from django.utils.module_loading import import_string

logger = logging.getLogger("comercial_kit.salud")

OK = "ok"
CAIDA = "caida"
VIGENCIA_S = 60
TOPE_S = 2.0
CANDADO_S = 10  # si el proceso que refresca muere, otro puede hacerlo pasado este tiempo

_dormir = time.sleep


def _cache():
    return caches[getattr(settings, "HEALTH_CHECK_CACHE", "default")]


def _llave(nombre: str) -> str:
    return f"comercial_kit.salud.{getattr(settings, 'SERVICE_NAME', 'comercial')}.{nombre}"


def _fuente(estado: str, ms: float | None = None, motivo: str | None = None) -> dict[str, Any]:
    ultima_ok = timezone.localtime().isoformat(timespec="seconds") if estado == OK else None
    return {"estado": estado, "ms": ms, "ultima_ok": ultima_ok, "motivo": motivo}


def _consultar(nombre: str, url: str, tope: float) -> dict[str, Any]:
    inicio = time.monotonic()
    try:
        codigo = requests.get(url, timeout=tope, allow_redirects=False).status_code
    except requests.RequestException as error:
        # El detalle trae direcciones internas: va al log y no a la respuesta
        logger.warning("Salud: %s no responde (%s)", nombre, type(error).__name__)
        return _fuente(CAIDA, motivo="no responde")
    ms = round((time.monotonic() - inicio) * 1000, 1)
    if codigo != 200:
        return _fuente(CAIDA, ms, f"respondió {codigo}")
    return _fuente(OK, ms)


def consultar_fuentes(urls: Mapping[str, str], tope: float = TOPE_S) -> dict[str, dict[str, Any]]:
    """Pide todas las direcciones a la vez, sin token. La que no responda en `tope` segundos queda caída."""
    estados = {nombre: _fuente(CAIDA, motivo="sin dirección") for nombre in urls}
    con_url = {nombre: url for nombre, url in urls.items() if url}
    if not con_url:
        return estados
    hilos = ThreadPoolExecutor(max_workers=len(con_url), thread_name_prefix="salud")
    try:
        futuros = {hilos.submit(_consultar, nombre, url, tope): nombre for nombre, url in con_url.items()}
        listos, _ = wait(futuros, timeout=tope)
        for futuro, nombre in futuros.items():
            if futuro not in listos:
                estados[nombre] = _fuente(CAIDA, motivo=f"no respondió en {tope:g} s")
            elif futuro.exception():
                logger.error("Salud: falló la consulta a %s (%s)", nombre, type(futuro.exception()).__name__)
                estados[nombre] = _fuente(CAIDA, motivo="no se pudo comprobar")
            else:
                estados[nombre] = futuro.result()
    finally:
        hilos.shutdown(wait=False, cancel_futures=True)
    return estados


def _sin_comprobar() -> dict[str, dict[str, Any]]:
    return {"fuentes": _fuente(CAIDA, motivo="no se pudo comprobar")}


def _refrescar(funcion, anterior: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    try:
        actual = {nombre: dict(datos) for nombre, datos in funcion().items()}
    except Exception:
        logger.exception("Salud: falló HEALTH_CHECK_SOURCES_FN")
        return _sin_comprobar()
    for nombre, datos in actual.items():
        if not datos.get("ultima_ok"):
            datos["ultima_ok"] = anterior.get(nombre, {}).get("ultima_ok")
    return actual


def estado_fuentes() -> dict[str, dict[str, Any]]:
    """Estado de cada fuente, con 60 s de antigüedad como máximo. Vacío si el servicio no declara fuentes.

    Con el valor vencido, una sola petición consulta las fuentes; las demás usan el anterior.
    """
    funcion = getattr(settings, "HEALTH_CHECK_SOURCES_FN", None)
    if isinstance(funcion, str) and funcion:
        funcion = import_string(funcion)
    if not callable(funcion):
        return {}

    cache, valor, candado = _cache(), _llave("fuentes"), _llave("candado")
    limite = time.monotonic() + TOPE_S + 0.5
    while True:
        guardado = cache.get(valor)
        if guardado and 0 <= time.time() - guardado["hora"] < VIGENCIA_S:
            return guardado["fuentes"]
        if cache.add(candado, 1, CANDADO_S):
            try:
                hora = time.time()  # la del inicio: el valor nunca pasa de 60 s de antigüedad
                fuentes = _refrescar(funcion, guardado["fuentes"] if guardado else {})
                cache.set(valor, {"hora": hora, "fuentes": fuentes}, None)
                return fuentes
            finally:
                cache.delete(candado)
        if guardado:
            return guardado["fuentes"]
        if time.monotonic() >= limite:
            return _sin_comprobar()
        _dormir(0.05)  # recién iniciado: todavía no hay valor anterior


def olvidar_fuentes() -> None:
    """Borra lo guardado; lo usan las pruebas."""
    _cache().delete_many([_llave("fuentes"), _llave("candado")])
