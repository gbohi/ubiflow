from django.apps import AppConfig


class AbsencesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'absences'
    verbose_name = 'Absences'

    def ready(self):
        from demandes import extensions
        from .extension import ExtensionAbsence
        extensions.enregistrer('absence', ExtensionAbsence())
