"""Tema Agora (`COMERCIAL_KIT_MARCA = "agora"`)."""

import hashlib
import re
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.checks import run_checks
from django.core.paginator import Paginator
from django.template import Context, Template
from django.template.loader import render_to_string

import comercial_kit
from comercial_kit.models import Aviso

RAIZ = Path(comercial_kit.__file__).parent
ESTATICOS = RAIZ / "static" / "comercial_kit"
TOKENS = ESTATICOS / "agora" / "tokens.css"

# SHA256SUMS del brandbook de Agora v0.1.0
OFICIALES = {
    "apple-touch-icon-180.png": "b5ae2a1c049c8b5ea892fbf251036e49a2bf1dab0fcec8763a2d6fa2b5394a99",
    "favicon.ico": "c8210aea429716a224c6697ece8274b9c5c6bfe2a9ef72f9f6b5534408197c05",
    "favicon.svg": "c6055f56d2f6e14c9a08ea4f32d7f3480fdf05e9b33dc325d3abdb31eb063cf9",
    "agora-icono-ajustes.svg": "96ccdf14a12457c9245b7249efc40a72d6672ec7bbc4bf8fc4a08983d577e028",
    "agora-icono-alerta.svg": "55d12a4ab63ab57164ff36576cf6520bddc76478f4eee4a9a283089cdbb0d453",
    "agora-icono-buscar.svg": "c5d0f14662003c3dbf9da0822a02ebc53a12a55aeabb3ee5f0d977b37e8c25c2",
    "agora-icono-canales.svg": "78c10aeda6bc4358e97d9228bb588121d0144d5ec92149a55950aa88b5c98a75",
    "agora-icono-cerrar.svg": "1156797aaec9e5ab6ffb8ac61388efae88f105912242fe904a4f222456501131",
    "agora-icono-compras.svg": "dfa77413a6e274e49c2d5e663c83ada0ed28ba1906fcdd22163c0bfe5779809b",
    "agora-icono-critica.svg": "18f8542942e126ce377c3558199c27e297052fe2dd985c19865e157c03949915",
    "agora-icono-exito.svg": "7daf574daf959361aa339431c72922756033c60d54797b94b2b0cabadae5b968",
    "agora-icono-info.svg": "7462aa37f8b3a5eeae340dbc99738dc24c5295b20ecad5fd1ac7c1e7b840db02",
    "agora-icono-reportes.svg": "3b21790d727f4da72aebc40eb270160f3cfc255fc62b145a8fa9d9a5a5fb08bb",
    "agora-icono-stock.svg": "b2f6ee629fa6b92cfde827a6f3c63e36dac0c963aea653540106d3e0c276bc3c",
    "agora-icono-ventas.svg": "3dab2a2923d29dc7bef37559f2a93f8639451f8d8c11926cc0f0518668ccb003",
    "agora-iconos-sprite.svg": "663a9bb7a03c18c9440bdd6d6db872c4d4120208aa5e5ce399eaba82e64e321b",
    "agora-lockup-horizontal-claro.svg": "4a16ea48f1028de4de78a01d933764a6e3d90a0c59f8ff100e05a4fd2f87bba9",
    "agora-lockup-horizontal-oscuro.svg": "f8fb9f21dcbcd677b7bd1bc079d58de9645c23f1c09d963b3da012cbf18895d7",
}
CSS_OFICIAL = "ffbd3249c266763b14828be8b3fe851145f072c817c290e80aa10b057dd8d647"


@pytest.fixture
def agora(settings):
    settings.COMERCIAL_KIT_MARCA = "agora"


# --- Contraste ---


def _temas():
    """Las variables de cada tema, leídas del CSS que recibe el navegador."""
    texto = re.sub(r"/\*.*?\*/", "", TOKENS.read_text(), flags=re.S)
    claro = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", re.search(r":root\s*\{(.*?)\}", texto, re.S)[1]))
    oscuro = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", re.search(r'\[data-theme="?dark"?\]\s*\{(.*?)\}', texto, re.S)[1]))
    return {"claro": claro, "oscuro": claro | oscuro}


def _color(variables, nombre):
    valor = variables[f"--{nombre}"].strip()
    while valor.startswith("var("):
        valor = variables[valor[4:-1].strip()].strip()
    return valor


def _luminancia(hexadecimal):
    canales = [int(hexadecimal[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contraste(a, b):
    alto, bajo = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (alto + 0.05) / (bajo + 0.05)


PARES = [
    *[(t, f, 7) for t in ("ink", "ink-2", "ink-3", "accent-text") for f in ("bg", "surface")],
    *[(t, f, 4.5) for t in ("info", "ok", "warn", "crit") for f in ("bg", "surface")],
    *[(t, f, 3) for t in ("line-control", "focus") for f in ("bg", "surface")],
    *[(f"serie-{n}", "surface", 3) for n in range(1, 6)],
    ("on-accent", "accent", 4.5),
    ("accent", "surface", 3),
]


@pytest.mark.parametrize("tema", ["claro", "oscuro"])
@pytest.mark.parametrize("texto,fondo,minimo", PARES)
def test_contraste(tema, texto, fondo, minimo):
    variables = _temas()[tema]
    assert _contraste(_color(variables, texto), _color(variables, fondo)) >= minimo


def test_contraste_detecta_un_par_malo():
    assert _contraste("#777777", "#888888") < 3


# --- Archivos de marca ---


def test_tokens_son_los_del_brandbook():
    cabecera, css = TOKENS.read_bytes().split(b"\n", 1)
    assert b"0.1.0" in cabecera and b"f6ffe91" in cabecera
    assert hashlib.sha256(css).hexdigest() == CSS_OFICIAL


@pytest.mark.parametrize("nombre,sha256", OFICIALES.items())
def test_logos_e_iconos_son_los_del_brandbook(nombre, sha256):
    assert hashlib.sha256((ESTATICOS / "svg" / "agora" / nombre).read_bytes()).hexdigest() == sha256


def test_colores_de_agora_solo_en_tokens():
    colores = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", TOKENS.read_text())}
    for archivo in RAIZ.rglob("*"):
        if archivo.suffix not in {".css", ".html", ".py", ".js"} or archivo == TOKENS:
            continue
        usados = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{6}\b", archivo.read_text())}
        # El blanco y el negro no son de Agora
        assert not (usados & colores) - {"#ffffff", "#000000"}, archivo
    for nombre in ("agora.css", "agora_admin.css"):
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b(?=[;,) ])", (ESTATICOS / "css" / nombre).read_text())


def test_css_solo_usa_variables_que_existen():
    definidas = set(re.findall(r"(--[\w-]+)\s*:", TOKENS.read_text()))
    for nombre in ("agora.css", "agora_admin.css"):
        css = (ESTATICOS / "css" / nombre).read_text()
        propias = set(re.findall(r"(--[\w-]+)\s*:", css))
        assert set(re.findall(r"var\((--[\w-]+)", css)) <= definidas | propias


# --- Pantallas ---


def _sin_codigo_en_linea(html):
    return not re.search(r"<style|\sstyle=|\son\w+=|<script(?![^>]*\ssrc=)", html)


def test_muestra_de_componentes(client, settings, agora):
    settings.DEBUG = True
    respuesta = client.get("/_componentes")
    html = respuesta.content.decode()
    assert respuesta.status_code == 200
    assert '<html lang="es-CL">' in html
    assert 'href="#contenido"' in html and 'id="contenido"' in html
    assert "Navarino" not in html and "AgoraOS" not in html
    assert not re.search(r'(?:src|href)="(?:https?:)?//', html)
    assert _sin_codigo_en_linea(html)
    assert html.index("js/tema.js") < html.index("css/agora.css") < html.index("<body")
    # La ayuda y el error existen con el id que Django anuncia
    for ids in re.findall(r'aria-describedby="([^"]+)"', html):
        for uno in ids.split():
            assert f'id="{uno}"' in html


@pytest.mark.parametrize("debug,marca", [(False, "agora"), (True, "")])
def test_muestra_solo_en_desarrollo(client, settings, debug, marca):
    settings.DEBUG = debug
    settings.COMERCIAL_KIT_MARCA = marca
    assert client.get("/_componentes").status_code == 404


@pytest.mark.django_db
def test_admin_agora(client, agora):
    client.force_login(get_user_model().objects.create_superuser("qa", "", "x"))
    Aviso.objects.create(origen="t", codigo="A1", mensaje="m", nivel=Aviso.NIVEL_CRITICO)
    html = client.get("/admin/comercial_kit/aviso/").content.decode()
    assert "css/agora_admin.css" in html and "navarino_admin.css" not in html
    assert "admin/js/theme.js" not in html and "js/tema.js" in html
    assert 'class="ak-estado ak-estado--critica"' in html
    assert "data-ak-tema" in html
    assert "style=" not in re.search(r'<td class="field-nivel_badge">.*?</td>', html, re.S)[0]


@pytest.mark.django_db
def test_admin_sin_marca_no_cambia(client):
    client.force_login(get_user_model().objects.create_superuser("qa", "", "x"))
    html = client.get("/admin/").content.decode()
    assert "navarino_admin.css" in html and "admin/js/theme.js" in html
    assert "agora" not in html.lower()


def test_base_sin_marca_no_cambia():
    html = render_to_string("comercial_kit/base.html")
    assert '<html lang="es">' in html and "Navarino Servicios Comerciales" in html
    assert "agora" not in html.lower() and "ak-" not in html


def test_marca_desconocida_se_avisa(settings):
    settings.COMERCIAL_KIT_MARCA = "otra"
    assert "comercial_kit.E001" in [e.id for e in run_checks()]


# --- Componentes ---


def _pinta(plantilla, **contexto):
    return Template("{% load comercial_kit %}" + plantilla).render(Context(contexto))


def test_estado_lleva_icono_y_palabra_y_escapa():
    html = _pinta("{% kit_estado 'critica' texto %}", texto="<b>x</b>")
    assert "<svg" in html and "&lt;b&gt;" in html


def test_icono_inexistente_falla():
    with pytest.raises(ValueError):
        _pinta("{% kit_icono 'no-existe' %}")


def test_estimado_y_sin_dato_explican_su_origen():
    estimado = render_to_string("comercial_kit/componentes/estimado.html", {"valor": "$1.000", "base": "Tarifa parecida"})
    sin_dato = render_to_string("comercial_kit/componentes/sin_dato.html", {"motivo": "La fuente no respondió"})
    assert "Estimado" in estimado and "$1.000" in estimado and "Tarifa parecida" in estimado
    assert "Sin dato" in sin_dato and "La fuente no respondió" in sin_dato
    assert not re.search(r">\s*\$?0\s*<", sin_dato)


def test_paginacion_conserva_los_filtros(rf):
    pagina = Paginator(range(230), 10).page(5)
    html = _pinta("{% kit_paginacion pagina 'campañas' %}", pagina=pagina, request=rf.get("/?canal=a&page=2"))
    assert 'aria-current="page"' in html and "41–50 de 230 campañas" in html
    assert "?canal=a&amp;page=6" in html
    assert "Anterior" not in _pinta("{% kit_paginacion p %}", p=Paginator(range(5), 10).page(1))


@pytest.mark.parametrize("tags,nivel", [("error", "critica"), ("extra warning", "alerta"), ("success", "exito"), ("", "info")])
def test_nivel_de_mensaje(tags, nivel):
    assert _pinta("{{ t|kit_nivel_mensaje }}", t=tags) == nivel


def test_mensajes_con_su_icono_y_sin_parrafos_vacios():
    from django.contrib.messages.storage.base import Message

    html = render_to_string("comercial_kit/_mensajes.html", {"messages": [Message(40, "No se guardó"), Message(25, "Listo")]})
    assert "ak-aviso--critica" in html and "ak-aviso--exito" in html and 'role="alert"' in html
    solo_titulo = render_to_string("comercial_kit/componentes/aviso.html", {"nivel": "info", "titulo": "Listo"})
    assert "<p></p>" not in solo_titulo
