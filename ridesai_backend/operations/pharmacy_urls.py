"""Pharmacy Vertical URL Configuration."""

from django.urls import path
from operations.pharmacy_views import (
    PharmacyMedicinesAPIView,
    PharmacyMedicineDetailAPIView,
    PharmacyMedicineBatchesAPIView,
    PharmacyBatchDetailAPIView,
    PharmacyInventorySummaryAPIView,
    PharmacyOrdersAPIView,
    PharmacyOrderDetailAPIView,
    PharmacyPrescriptionsQueueAPIView,
    PharmacyPrescriptionReviewAPIView,
    PharmacyCustomersAPIView,
    PharmacyCustomerDetailAPIView,
    PharmacyRefillsAPIView,
    PharmacyRefillDetailAPIView,
    PharmacyDashboardSummaryAPIView,
    PharmacyReportsAPIView,
)

urlpatterns = [
    path("dashboard-summary/", PharmacyDashboardSummaryAPIView.as_view(), name="pharmacy-dashboard-summary"),
    path("reports/", PharmacyReportsAPIView.as_view(), name="pharmacy-reports"),
    path("medicines/", PharmacyMedicinesAPIView.as_view(), name="pharmacy-medicines"),
    path("medicines/<int:pk>/", PharmacyMedicineDetailAPIView.as_view(), name="pharmacy-medicine-detail"),
    path("medicines/<int:pk>/batches/", PharmacyMedicineBatchesAPIView.as_view(), name="pharmacy-medicine-batches"),
    path("batches/<int:pk>/", PharmacyBatchDetailAPIView.as_view(), name="pharmacy-batch-detail"),
    path("inventory-summary/", PharmacyInventorySummaryAPIView.as_view(), name="pharmacy-inventory-summary"),
    path("orders/", PharmacyOrdersAPIView.as_view(), name="pharmacy-orders"),
    path("orders/<int:pk>/", PharmacyOrderDetailAPIView.as_view(), name="pharmacy-order-detail"),
    path("prescriptions/", PharmacyPrescriptionsQueueAPIView.as_view(), name="pharmacy-prescriptions"),
    path("prescriptions/<int:pk>/review/", PharmacyPrescriptionReviewAPIView.as_view(), name="pharmacy-prescription-review"),
    path("customers/", PharmacyCustomersAPIView.as_view(), name="pharmacy-customers"),
    path("customers/<int:pk>/", PharmacyCustomerDetailAPIView.as_view(), name="pharmacy-customer-detail"),
    path("refills/", PharmacyRefillsAPIView.as_view(), name="pharmacy-refills"),
    path("refills/<int:pk>/", PharmacyRefillDetailAPIView.as_view(), name="pharmacy-refill-detail"),
]
