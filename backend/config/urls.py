"""
Ulimi Connect root URL configuration.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import HttpResponse, JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.authentication.api_settings_views import PermissionsMatrixView, SecuritySettingsView
from apps.authentication.views import UserPreferencesTimezoneView, UserPreferencesView


def root_view(request):
    return HttpResponse(
        "Ulimi Connect API: see /api/docs/ for documentation",
        content_type="text/plain; charset=utf-8",
    )


def healthz_view(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("", root_view, name="root"),
    path("healthz/", healthz_view, name="healthz"),
    # ── Africa's Talking USSD (no /api prefix) ───────────────────────
    path("ussd/", include("apps.ussd.urls")),
    # ── Admin ──────────────────────────────────────────────────────
    path("admin/", admin.site.urls),
    # ── API documentation ──────────────────────────────────────────
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    # ── App APIs ───────────────────────────────────────────────────
    path("api/v1/auth/", include("apps.authentication.urls")),
    path("api/v1/settings/user-preferences/", UserPreferencesView.as_view(), name="user-preferences"),
    path(
        "api/v1/settings/user-preferences/timezone/",
        UserPreferencesTimezoneView.as_view(),
        name="user-preferences-timezone",
    ),
    path("api/v1/settings/security/", SecuritySettingsView.as_view(), name="settings-security"),
    path("api/v1/settings/permissions/", PermissionsMatrixView.as_view(), name="settings-permissions"),
    path("api/v1/drafts/", include("apps.authentication.draft_urls")),
    path("api/v1/", include("apps.farmers.urls")),
    path("api/v1/", include("apps.payments.urls")),
    path("api/v1/marketplace/", include("apps.marketplace.urls")),
    path("api/v1/operations/", include("apps.deliveries.ops_urls")),
    path("api/v1/deliveries/", include("apps.deliveries.urls")),
    path("api/v1/analytics/", include("apps.analytics.urls")),
    path("api/v1/blockchain/", include("apps.blockchain.urls")),
    path("api/v1/cropguard/", include("apps.cropguard.urls")),
    path("api/v1/", include("apps.market_prices.urls")),
    path("api/v1/agrobot/", include("apps.agrobot.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/storage/", include("config.storage_urls")),
    path("api/v1/", include("config.admin_urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
