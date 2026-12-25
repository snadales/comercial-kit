"""Modelos centrales de comercial-kit (K2, K6, K7)."""

import json
import hashlib
import secrets
import logging
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, models, transaction
from django.db.models import F, Q
from django.utils import timezone
from simple_history.models import HistoricalRecords

from comercial_kit.op_connect import resolve_op_reference

logger = logging.getLogger("comercial_kit.models")


class Parametro(models.Model):
    """Parámetro de configuración y negocio persistido en base de datos (K6).
    
    Todo lo que no sean las 4 variables base de entorno vive aquí.
    Soporta referencias op:// resueltas dinámicamente con 1Password Connect.
    """

    TIPO_STRING = "string"
    TIPO_INTEGER = "integer"
    TIPO_FLOAT = "float"
    TIPO_BOOLEAN = "boolean"
    TIPO_JSON = "json"

    TIPOS = [
        (TIPO_STRING, "Texto (String)"),
        (TIPO_INTEGER, "Entero (Integer)"),
        (TIPO_FLOAT, "Decimal (Float)"),
        (TIPO_BOOLEAN, "Booleano (Boolean)"),
        (TIPO_JSON, "JSON Estructurado"),
    ]

    clave = models.CharField(max_length=120, unique=True, db_index=True)
    valor = models.TextField(blank=True, default="")
    tipo = models.CharField(max_length=20, choices=TIPOS, default=TIPO_STRING)
    descripcion = models.CharField(max_length=255, blank=True, default="")
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Parámetro"
        verbose_name_plural = "Parámetros"
        ordering = ["clave"]

    def __str__(self):
        return f"{self.clave} ({self.tipo})"

    def valor_casteado(self):
        """Devuelve el valor según el tipo configurado, resolviendo op:// si aplica."""
        raw = self.valor.strip()
        # Resolución de secretos op://
        if raw.startswith("op://"):
            raw = resolve_op_reference(raw)

        if self.tipo == self.TIPO_INTEGER:
            try:
                return int(raw)
            except (ValueError, TypeError):
                return 0
        elif self.tipo == self.TIPO_FLOAT:
            try:
                return float(raw)
            except (ValueError, TypeError):
                return 0.0
        elif self.tipo == self.TIPO_BOOLEAN:
            return raw.lower() in ("true", "1", "t", "y", "yes", "si", "sí")
        elif self.tipo == self.TIPO_JSON:
            try:
                return json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                return {}
        return raw

    @classmethod
    def get(cls, clave: str, default=None):
        """Obtiene un parámetro por clave casteado a su tipo."""
        try:
            param = cls.objects.get(clave=clave)
            return param.valor_casteado()
        except cls.DoesNotExist:
            return default
        except Exception as e:
            logger.warning("Error obteniendo parámetro '%s': %s", clave, str(e))
            return default

    @classmethod
    def set(cls, clave: str, valor, tipo: str = TIPO_STRING, descripcion: str = ""):
        """Crea o actualiza un parámetro."""
        if tipo == cls.TIPO_JSON and not isinstance(valor, str):
            val_str = json.dumps(valor)
        else:
            val_str = str(valor)

        param, _ = cls.objects.update_or_create(
            clave=clave,
            defaults={"valor": val_str, "tipo": tipo, "descripcion": descripcion},
        )
        return param


class ConsumidorToken(models.Model):
    """Token de autenticación por consumidor con hash SHA-256 (K2)."""

    ALCANCE_LECTURA = "lectura"
    ALCANCE_ESCRITURA = "escritura"
    ALCANCES = [
        (ALCANCE_LECTURA, "Solo Lectura"),
        (ALCANCE_ESCRITURA, "Lectura y Escritura"),
    ]

    nombre = models.CharField(max_length=100)
    hash_token = models.CharField(max_length=64, unique=True, db_index=True)
    alcance = models.CharField(max_length=20, choices=ALCANCES, default=ALCANCE_LECTURA)
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Token de Consumidor"
        verbose_name_plural = "Tokens de Consumidores"

    def __str__(self):
        return f"{self.nombre} ({self.alcance}) [{'Activo' if self.activo else 'Inactivo'}]"

    @property
    def is_authenticated(self) -> bool:
        """Compatibilidad con request.user.is_authenticated de DRF."""
        return bool(self.activo)

    @classmethod
    def hash_str(cls, raw_token: str) -> str:
        return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()

    @classmethod
    def crear_token(cls, nombre: str, alcance: str = ALCANCE_LECTURA) -> tuple["ConsumidorToken", str]:
        """Genera un nuevo token seguro y devuelve (instancia, raw_token)."""
        raw_token = f"nav_{secrets.token_urlsafe(32)}"
        token_hash = cls.hash_str(raw_token)
        obj = cls.objects.create(nombre=nombre, hash_token=token_hash, alcance=alcance, activo=True)
        return obj, raw_token

    @classmethod
    def autenticar(cls, raw_token: str) -> "ConsumidorToken | None":
        """Busca y verifica un token activo por su hash."""
        if not raw_token:
            return None
        h = cls.hash_str(raw_token)
        try:
            return cls.objects.get(hash_token=h, activo=True)
        except cls.DoesNotExist:
            return None


class Aviso(models.Model):
    """Registro de avisos y alertas operativas (K7).
    
    Regla estricta: Solo avisos, nunca bloqueos.
    Guardar un aviso no lo envía: cada servicio decide cuándo llamar a `HubAlertasAdapter`.
    """

    NIVEL_INFO = "info"
    NIVEL_AVISO = "aviso"
    NIVEL_CRITICO = "critico"
    NIVELES = [
        (NIVEL_INFO, "Informativo"),
        (NIVEL_AVISO, "Aviso"),
        (NIVEL_CRITICO, "Crítico"),
    ]

    ESTADO_ABIERTO = "abierto"
    ESTADO_VISTO = "visto"
    ESTADO_CERRADO = "cerrado"
    ESTADOS = [
        (ESTADO_ABIERTO, "Abierto"),
        (ESTADO_VISTO, "Visto"),
        (ESTADO_CERRADO, "Cerrado"),
    ]

    # Qué hizo `registrar`
    NUEVO = "nuevo"
    SUBIO_NIVEL = "subio_nivel"
    SIN_CAMBIO = "sin_cambio"
    SILENCIADO = "silenciado"

    PESO_NIVEL = {NIVEL_INFO: 0, NIVEL_AVISO: 1, NIVEL_CRITICO: 2}

    origen = models.CharField(max_length=100)
    codigo = models.CharField(max_length=20, db_index=True)
    objeto = models.CharField(max_length=100, blank=True, default="")
    mensaje = models.TextField()
    nivel = models.CharField(max_length=20, choices=NIVELES, default=NIVEL_AVISO)
    estado = models.CharField(max_length=20, choices=ESTADOS, default=ESTADO_ABIERTO)
    metadata = models.JSONField(default=dict, blank=True)
    huella = models.CharField(max_length=64, null=True, blank=True, db_index=True, editable=False)
    huella_datos = models.CharField(max_length=64, blank=True, default="", editable=False)
    veces = models.PositiveIntegerField(default=1)
    notificado_en = models.DateTimeField(null=True, blank=True)
    notificado_clave = models.CharField(max_length=200, blank=True, default="")
    cerrado_en = models.DateTimeField(null=True, blank=True)
    cerrado_por = models.CharField(max_length=150, blank=True, default="")
    motivo_cierre = models.CharField(max_length=300, blank=True, default="")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    history = HistoricalRecords()

    class Meta:
        verbose_name = "Aviso"
        verbose_name_plural = "Avisos"
        ordering = ["-creado_en"]
        constraints = [
            models.UniqueConstraint(
                fields=["huella"], condition=~Q(estado="cerrado"), name="aviso_huella_unica_sin_cerrar"
            )
        ]

    def __str__(self):
        return f"[{self.nivel.upper()}] {self.codigo} ({self.objeto}): {self.mensaje[:40]}"

    @staticmethod
    def _sha256(texto: str) -> str:
        return hashlib.sha256(texto.encode("utf-8")).hexdigest()

    @classmethod
    def _abierto(cls, origen: str, codigo: str, objeto: str, huella: str) -> "Aviso | None":
        """El aviso sin cerrar de este problema. Los anteriores a la v1.1.0 no tienen huella."""
        return (
            cls.objects.select_for_update()
            .exclude(estado=cls.ESTADO_CERRADO)
            .filter(Q(huella=huella) | Q(huella=None, origen=origen, codigo=codigo, objeto=objeto))
            .order_by(F("huella").desc(nulls_last=True), "-pk")
            .first()
        )

    @classmethod
    def registrar(
        cls, origen: str, codigo: str, objeto: str, mensaje: str, nivel: str, metadata: dict, datos
    ) -> tuple["Aviso", str]:
        """Deja un solo aviso sin cerrar por problema. Devuelve el aviso y qué cambió.

        `datos`: solo los valores que causan el aviso (precios, umbral), nunca fechas ni textos. Si una
        persona cerró el aviso, no se repite mientras sigan iguales y el nivel no suba.
        """
        huella = cls._sha256(f"{origen}|{codigo}|{objeto}")
        huella_datos = cls._sha256(
            json.dumps(datos, cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        )
        for ultimo_intento in (False, True):
            try:
                with transaction.atomic():
                    return cls._registrar(
                        origen, codigo, objeto, mensaje, nivel, metadata, huella, huella_datos
                    )
            except IntegrityError:  # otro proceso lo creó recién: ahora se encuentra abierto
                if ultimo_intento:
                    raise

    @classmethod
    def _registrar(cls, origen, codigo, objeto, mensaje, nivel, metadata, huella, huella_datos):
        aviso = cls._abierto(origen, codigo, objeto, huella)
        if aviso:
            subio = cls.PESO_NIVEL[nivel] > cls.PESO_NIVEL[aviso.nivel]
            if subio and nivel == cls.NIVEL_CRITICO:
                aviso.estado, aviso.notificado_en = cls.ESTADO_ABIERTO, None  # visto como aviso, no como crítico
            aviso.mensaje, aviso.nivel, aviso.metadata = mensaje, nivel, metadata or {}
            aviso.huella, aviso.huella_datos = huella, huella_datos
            aviso.veces += 1
            aviso.save()
            return aviso, cls.SUBIO_NIVEL if subio else cls.SIN_CAMBIO

        cerrado = cls.objects.filter(huella=huella).order_by("-pk").first()
        if (
            cerrado
            and cerrado.cerrado_por  # lo cerró una persona
            and cerrado.huella_datos == huella_datos
            and cls.PESO_NIVEL[nivel] <= cls.PESO_NIVEL[cerrado.nivel]
        ):
            return cerrado, cls.SILENCIADO

        aviso = cls.objects.create(
            origen=origen,
            codigo=codigo,
            objeto=objeto,
            mensaje=mensaje,
            nivel=nivel,
            metadata=metadata or {},
            huella=huella,
            huella_datos=huella_datos,
        )
        return aviso, cls.NUEVO

    def cerrar(self, usuario, motivo: str) -> bool:
        """Cierre a mano, con motivo. Devuelve `False` si ya estaba cerrado."""
        usuario, motivo = str(usuario or "").strip(), str(motivo or "").strip()
        if not usuario:
            raise ValidationError("Falta indicar quién cierra el aviso.")
        if not motivo:
            raise ValidationError("Escribe el motivo del cierre.")
        if len(motivo) > 300:
            raise ValidationError("El motivo del cierre admite hasta 300 caracteres.")
        return self._cerrar(usuario[:150], motivo)

    @classmethod
    def resolver(cls, origen: str, codigo: str, objeto: str) -> bool:
        """Cierre automático: el problema ya no existe. Devuelve si había un aviso sin cerrar."""
        with transaction.atomic():
            aviso = cls._abierto(origen, codigo, objeto, cls._sha256(f"{origen}|{codigo}|{objeto}"))
            return aviso is not None and aviso._cerrar("", "")

    def _cerrar(self, usuario: str, motivo: str) -> bool:
        with transaction.atomic():
            actual = type(self).objects.select_for_update().get(pk=self.pk)
            cambia = actual.estado != self.ESTADO_CERRADO
            if cambia:
                actual.estado, actual.cerrado_en = self.ESTADO_CERRADO, timezone.now()
                actual.cerrado_por, actual.motivo_cierre = usuario, motivo
                actual.save()
        self.refresh_from_db()
        return cambia
