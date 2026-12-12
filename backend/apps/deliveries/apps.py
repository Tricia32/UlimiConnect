from django.apps import AppConfig


class DeliveriesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.deliveries'
    verbose_name = 'Deliveries and operations'

    def ready(self):
        from auditlog.registry import auditlog

        from . import models

        for model in (
            models.Delivery,
            models.DeliveryDocument,
            models.Transporter,
            models.DriverProfile,
            models.TemperatureReading,
            models.FarmerConsent,
        ):
            if not auditlog.contains(model):
                auditlog.register(model)
