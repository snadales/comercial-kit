"""Página `/_componentes`: un ejemplo de cada componente, solo en desarrollo."""

from django import forms
from django.conf import settings
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render

from comercial_kit.marca import es_agora
from comercial_kit.templatetags.comercial_kit import ESTADOS, kit_estado


class EjemploForm(forms.Form):
    producto = forms.CharField(label="Producto", help_text="Nombre o código", max_length=80)
    precio = forms.IntegerField(
        label="Precio con descuento", min_value=1, error_messages={"required": "Escribe un precio mayor que 0."}
    )
    canal = forms.ChoiceField(label="Canal", choices=[("a", "Canal A"), ("b", "Canal B")])
    notas = forms.CharField(label="Notas", required=False, widget=forms.Textarea(attrs={"rows": 2}))


def componentes(request):
    if not (settings.DEBUG and es_agora()):
        raise Http404
    formulario = EjemploForm({"producto": "Lámpara de mesa", "precio": "", "canal": "a"})
    pagina = Paginator(range(230), 10).get_page(request.GET.get("pagina", 5))
    contexto = {
        "estados": ESTADOS,
        "formulario": formulario,
        "pagina": pagina,
        "columnas": [
            {"texto": "Campaña", "orden": "ascending"},
            {"texto": "Canal"},
            {"texto": "Estado"},
            {"texto": "Precio", "numero": True},
        ],
        "filas": [
            ["Verano", "Canal A", kit_estado("exito", "Vigente"), "$19.990"],
            ["Vuelta a clases", "Canal B", kit_estado("info", "Programada"), "$8.490"],
            ["Liquidación", "Canal A", kit_estado("critica", "Por debajo del costo"), kit_estado("sin-dato")],
        ],
    }
    return render(request, "comercial_kit/desarrollo/componentes.html", contexto)
