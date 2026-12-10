from django.urls import path

from .dispatch_views import (
    DispatchSummaryAPIView,
    DispatchTicketAdvanceAPIView,
    DispatchTicketDetailAPIView,
    DispatchTicketListCreateAPIView,
)

urlpatterns = [
    path("", DispatchTicketListCreateAPIView.as_view(), name="dispatch-list-create"),
    path("summary/", DispatchSummaryAPIView.as_view(), name="dispatch-summary"),
    path("<int:pk>/", DispatchTicketDetailAPIView.as_view(), name="dispatch-detail"),
    path("<int:pk>/advance/", DispatchTicketAdvanceAPIView.as_view(), name="dispatch-advance"),
]
