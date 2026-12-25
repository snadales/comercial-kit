"""Etiquetas de plantilla del kit: marca, iconos, etiqueta de estado y paginación."""

from django import template
from django.http import QueryDict
from django.templatetags.static import static
from django.utils.html import format_html

from comercial_kit.marca import marca

register = template.Library()

DEL_BRANDBOOK = frozenset(
    "ventas stock compras reportes canales alerta exito critica info buscar cerrar ajustes".split()
)
# Los que el brandbook no trae, con su misma caja (24 px) y trazo (1,75)
PROPIOS = {
    "estimado": "M4 9.5c2.7-3 5.3-3 8 0s5.3 3 8 0M4 15.5c2.7-3 5.3-3 8 0s5.3 3 8 0",
    "sin-dato": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12h8",
    "menu": "M4 7h16M4 12h16M4 17h16",
}
ESTADOS = {
    "info": "Información",
    "exito": "Correcto",
    "alerta": "Atención",
    "critica": "Crítico",
    "estimado": "Estimado",
    "sin-dato": "Sin dato",
}

register.simple_tag(marca, name="kit_marca")


@register.simple_tag
def kit_icono(nombre):
    """Icono decorativo: el texto de al lado dice lo mismo."""
    if nombre in PROPIOS:
        trazo = format_html(
            '<path d="{}" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
            'stroke-linejoin="round"/>',
            PROPIOS[nombre],
        )
    elif nombre in DEL_BRANDBOOK:
        sprite = static("comercial_kit/svg/agora/agora-iconos-sprite.svg")
        trazo = format_html('<use href="{}#i-{}"/>', sprite, nombre)
    else:
        raise ValueError(f"No existe el icono {nombre!r}")
    return format_html(
        '<svg class="ak-icono" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" focusable="false">{}</svg>',
        trazo,
    )


@register.simple_tag
def kit_estado(estado, texto=""):
    """Etiqueta de estado: icono, palabra y color, nunca solo color."""
    palabra = texto or ESTADOS[estado]
    return format_html(
        '<span class="ak-estado ak-estado--{}">{}<span>{}</span></span>', estado, kit_icono(estado), palabra
    )


@register.filter
def kit_nivel_mensaje(tags):
    for nivel, estado in (("error", "critica"), ("warning", "alerta"), ("success", "exito")):
        if nivel in (tags or "").split():
            return estado
    return "info"


@register.filter
def kit_con_columnas(fila, columnas):
    """Cada celda con el dato de si su columna es numérica."""
    return [(celda, columna.get("numero", False)) for celda, columna in zip(fila, columnas)]


@register.inclusion_tag("comercial_kit/componentes/paginacion.html", takes_context=True)
def kit_paginacion(context, pagina, nombre="resultados", parametro="page"):
    """Paginación de una `Page` de Django. Conserva los filtros de la dirección."""
    request = context.get("request")

    def direccion(numero):
        consulta = request.GET.copy() if request else QueryDict(mutable=True)
        consulta[parametro] = numero
        return "?" + consulta.urlencode()

    paginador = pagina.paginator
    numeros = [
        {"numero": n, "url": direccion(n) if isinstance(n, int) else ""}
        for n in paginador.get_elided_page_range(pagina.number, on_each_side=1, on_ends=1)
    ]
    return {
        "pagina": pagina,
        "nombre": nombre,
        "numeros": numeros,
        "anterior": direccion(pagina.previous_page_number()) if pagina.has_previous() else "",
        "siguiente": direccion(pagina.next_page_number()) if pagina.has_next() else "",
    }
