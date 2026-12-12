from django.contrib import admin
from django import forms
from .models import Delivery, DeliveryDocument


class DeliveryAdminForm(forms.ModelForm):
    class Meta:
        model = Delivery
        fields = '__all__'

    def clean_driver(self):
        driver = self.cleaned_data.get('driver')
        if driver and driver.role != 'driver':
            raise forms.ValidationError('Assigned user must have the driver role.')
        return driver


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    form = DeliveryAdminForm
    list_display = ('id', 'farmer', 'produce', 'status', 'driver', 'created_at')
    list_filter = ('status', 'cold_chain_required')
    raw_id_fields = ('farmer', 'driver')

    def save_model(self, request, obj, form, change):
        if obj.driver_id and obj.status == Delivery.Status.REQUESTED:
            obj.status = Delivery.Status.ASSIGNED
        super().save_model(request, obj, form, change)


@admin.register(DeliveryDocument)
class DeliveryDocumentAdmin(admin.ModelAdmin):
    list_display = ('id', 'delivery', 'kind', 'uploaded_by', 'created_at')
    readonly_fields = ('delivery', 'kind', 'reference', 'uploaded_by', 'created_at', 'file')

    def has_add_permission(self, request):
        return False
