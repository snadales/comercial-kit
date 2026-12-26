from django.apps import AppConfig


class ComercialKitConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "comercial_kit"
    verbose_name = "Comercial Kit Navarino"

    def ready(self):
        # Importarlo también registra su comprobación
        from comercial_kit.marca import es_agora

        if es_agora():
            self.verbose_name = "Avisos y parámetros"
