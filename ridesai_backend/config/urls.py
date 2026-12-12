import re
from django.conf import settings
from django.urls import include, path, re_path
from django.contrib import admin
from django.views.static import serve


def _serve_media(request, path):
    return serve(request, path, document_root=settings.MEDIA_ROOT)


urlpatterns = [
    path("api/accounts/", include("accounts.urls")),
    path('admin/', admin.site.urls),
    path("api/billing/", include("billing.urls")),
    path("api/companies/", include("companies.urls")),
    path("api/operations/", include("operations.urls")),
    path("api/dashboard/", include("operations.dashboard_urls")),
    path("api/kitchen/", include("operations.kitchen_urls")),
    path("api/rider/", include("operations.rider_urls")),
    path("api/pharmacy/", include("operations.pharmacy_urls")),
    path("api/clinic/", include("operations.clinic_urls")),
    path("api/hospital/", include("operations.hospital_urls")),
    path("api/retail/", include("operations.retail_urls")),
    path("api/superadmin/", include("operations.superadmin_urls")),
    path("api/v1/external/", include("operations.external_api_urls")),
    path("api/enterprise-copilot/", include("operations.enterprise_copilot.urls")),
]

_media_prefix = str(getattr(settings, "MEDIA_URL", "/media/")).lstrip("/")
if _media_prefix and "://" not in _media_prefix:
    urlpatterns += [
        re_path(rf"^{re.escape(_media_prefix)}(?P<path>.*)$", _serve_media),
    ]