from django.urls import path

from .views import (
    EnterpriseCopilotActionExecuteAPIView,
    EnterpriseCopilotActionListAPIView,
    EnterpriseCopilotActionRejectAPIView,
    EnterpriseCopilotResearchAPIView,
    EnterpriseCopilotSessionDetailAPIView,
    EnterpriseCopilotSessionListAPIView,
    EnterpriseCopilotSuggestionsAPIView,
    EnterpriseDocumentDetailAPIView,
    EnterpriseDocumentListCreateAPIView,
)

urlpatterns = [
    path("documents/", EnterpriseDocumentListCreateAPIView.as_view(), name="enterprise-doc-list"),
    path("documents", EnterpriseDocumentListCreateAPIView.as_view()),
    path("documents/<int:doc_id>/", EnterpriseDocumentDetailAPIView.as_view(), name="enterprise-doc-detail"),
    path("documents/<int:doc_id>", EnterpriseDocumentDetailAPIView.as_view()),
    path("sessions/", EnterpriseCopilotSessionListAPIView.as_view(), name="enterprise-session-list"),
    path("sessions", EnterpriseCopilotSessionListAPIView.as_view()),
    path("sessions/<int:session_id>/", EnterpriseCopilotSessionDetailAPIView.as_view(), name="enterprise-session-detail"),
    path("sessions/<int:session_id>", EnterpriseCopilotSessionDetailAPIView.as_view()),
    path("research/", EnterpriseCopilotResearchAPIView.as_view(), name="enterprise-research"),
    path("research", EnterpriseCopilotResearchAPIView.as_view()),
    path("suggestions/", EnterpriseCopilotSuggestionsAPIView.as_view(), name="enterprise-suggestions"),
    path("suggestions", EnterpriseCopilotSuggestionsAPIView.as_view()),
    path("actions/", EnterpriseCopilotActionListAPIView.as_view(), name="enterprise-action-list"),
    path("actions", EnterpriseCopilotActionListAPIView.as_view()),
    path("actions/<int:action_id>/execute/", EnterpriseCopilotActionExecuteAPIView.as_view(), name="enterprise-action-execute"),
    path("actions/<int:action_id>/execute", EnterpriseCopilotActionExecuteAPIView.as_view()),
    path("actions/<int:action_id>/reject/", EnterpriseCopilotActionRejectAPIView.as_view(), name="enterprise-action-reject"),
    path("actions/<int:action_id>/reject", EnterpriseCopilotActionRejectAPIView.as_view()),
]
