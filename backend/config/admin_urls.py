from django.urls import path

from . import admin_views


urlpatterns = [
    path("analytics/admin-dashboard/", admin_views.AdminDashboardSummaryView.as_view(), name="admin-dashboard-summary"),
    path("analytics/admin-dashboard/registrations-by-province/", admin_views.AdminDashboardRegistrationsByProvinceView.as_view(), name="admin-dashboard-registrations-by-province"),
    path("analytics/admin-dashboard/daily-payment-volume/", admin_views.AdminDashboardDailyPaymentVolumeView.as_view(), name="admin-dashboard-daily-payment-volume"),
    path("audit/logs/", admin_views.AuditLogListView.as_view(), name="audit-log-list"),
    path("audit/logs/export/", admin_views.AuditLogExportView.as_view(), name="audit-log-export"),
    path("audit/logs/<int:log_id>/", admin_views.AuditLogDetailView.as_view(), name="audit-log-detail"),
    path("settings/notification-templates/", admin_views.NotificationTemplateListView.as_view(), name="settings-notification-templates"),
    path("settings/notification-templates/<str:template_id>/", admin_views.NotificationTemplateDetailView.as_view(), name="settings-notification-template-detail"),
    path("settings/integrations/health/", admin_views.IntegrationHealthView.as_view(), name="settings-integration-health"),
    path("settings/prices/reference/", admin_views.ReferencePriceSettingsView.as_view(), name="settings-reference-price"),
]