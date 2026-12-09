"""URL Configuration for Live Google Sheets & Multi-Department Webhooks (/api/operations/integrations/)."""

from django.urls import path
from operations.integrations_views import (
    DepartmentWebhookDetailAPIView,
    DepartmentWebhookListCreateAPIView,
    DepartmentWebhookTestAPIView,
    GoogleSheetConnectionDetailAPIView,
    GoogleSheetConnectionListCreateAPIView,
    GoogleSheetConnectionTestAPIView,
    GoogleSheetScriptGuideAPIView,
    IntegrationDeliveryLogListAPIView,
    IntegrationDeliveryLogRetryAPIView,
    IntegrationLocalTestReceiverAPIView,
)

urlpatterns = [
    path("sheets/script/", GoogleSheetScriptGuideAPIView.as_view(), name="integrations-sheets-script"),
    path("sheets/", GoogleSheetConnectionListCreateAPIView.as_view(), name="integrations-sheets-list"),
    path("sheets/<int:pk>/", GoogleSheetConnectionDetailAPIView.as_view(), name="integrations-sheets-detail"),
    path("sheets/<int:pk>/test/", GoogleSheetConnectionTestAPIView.as_view(), name="integrations-sheets-test"),
    path("webhooks/", DepartmentWebhookListCreateAPIView.as_view(), name="integrations-webhooks-list"),
    path("webhooks/<int:pk>/", DepartmentWebhookDetailAPIView.as_view(), name="integrations-webhooks-detail"),
    path("webhooks/<int:pk>/test/", DepartmentWebhookTestAPIView.as_view(), name="integrations-webhooks-test"),
    path("logs/", IntegrationDeliveryLogListAPIView.as_view(), name="integrations-logs-list"),
    path("logs/<int:pk>/retry/", IntegrationDeliveryLogRetryAPIView.as_view(), name="integrations-logs-retry"),
    path("test-receiver/", IntegrationLocalTestReceiverAPIView.as_view(), name="integrations-test-receiver"),
]
