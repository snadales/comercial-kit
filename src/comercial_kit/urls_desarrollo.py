"""Muestra de componentes. Inclúyelas solo si `DEBUG` está activo; la vista responde 404 si no lo está."""

from django.urls import path

from comercial_kit.desarrollo import componentes

urlpatterns = [path("_componentes", componentes, name="kit-componentes")]
