from django.urls import path

from .crm_ems_views import (
    EMSAnalyticsAPIView,
    EMSShiftCheckInAPIView,
    EMSShiftCheckOutAPIView,
    EMSShiftDetailAPIView,
    EMSShiftListCreateAPIView,
)

urlpatterns = [
    path("shifts/", EMSShiftListCreateAPIView.as_view(), name="ems-shifts-list"),
    path("shifts/<int:pk>/", EMSShiftDetailAPIView.as_view(), name="ems-shifts-detail"),
    path("shifts/<int:pk>/check-in/", EMSShiftCheckInAPIView.as_view(), name="ems-shifts-checkin"),
    path("shifts/<int:pk>/check-out/", EMSShiftCheckOutAPIView.as_view(), name="ems-shifts-checkout"),
    path("analytics/", EMSAnalyticsAPIView.as_view(), name="ems-analytics"),
]
