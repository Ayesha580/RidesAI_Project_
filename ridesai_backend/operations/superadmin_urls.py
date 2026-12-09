"""Platform Owner / Super Admin URL Configuration (/api/superadmin/)."""

from django.urls import path
from operations.superadmin_views import (
    SuperAdminOverviewAPIView,
    SuperAdminCompaniesAPIView,
    SuperAdminCompanyFeaturesAPIView,
    SuperAdminCompanyStatusAPIView,
    SuperAdminAuditLogsAPIView,
)

urlpatterns = [
    path("overview/", SuperAdminOverviewAPIView.as_view(), name="superadmin-overview"),
    path("companies/", SuperAdminCompaniesAPIView.as_view(), name="superadmin-companies"),
    path("companies/<int:pk>/status/", SuperAdminCompanyStatusAPIView.as_view(), name="superadmin-company-status"),
    path("companies/<int:pk>/features/", SuperAdminCompanyFeaturesAPIView.as_view(), name="superadmin-company-features"),
    path("audit-logs/", SuperAdminAuditLogsAPIView.as_view(), name="superadmin-audit-logs"),
]
