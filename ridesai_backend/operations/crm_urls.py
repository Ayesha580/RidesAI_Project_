from django.urls import path

from .crm_ems_views import (
    CRMFollowUpCompleteAPIView,
    CRMFollowUpDetailAPIView,
    CRMFollowUpListCreateAPIView,
    CRMProfileDetailAPIView,
    CRMProfileListCreateAPIView,
    CRMSummaryAPIView,
)

urlpatterns = [
    path("summary/", CRMSummaryAPIView.as_view(), name="crm-summary"),
    path("profiles/", CRMProfileListCreateAPIView.as_view(), name="crm-profiles-list"),
    path("profiles/<int:pk>/", CRMProfileDetailAPIView.as_view(), name="crm-profiles-detail"),
    path("followups/", CRMFollowUpListCreateAPIView.as_view(), name="crm-followups-list"),
    path("followups/<int:pk>/", CRMFollowUpDetailAPIView.as_view(), name="crm-followups-detail"),
    path("followups/<int:pk>/complete/", CRMFollowUpCompleteAPIView.as_view(), name="crm-followups-complete"),
]
