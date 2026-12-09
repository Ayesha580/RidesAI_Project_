from django.urls import path

from .views import (
    BillingOverviewAPIView,
    CancelSubscriptionAPIView,
    CompleteRenewalAPIView,
    CustomerSessionAPIView,
    PolarWebhookAPIView,
    PublicPlansAPIView,
    PublicPricingConfigAPIView,
    ResumeSubscriptionAPIView,SelectPlanAPIView
)

urlpatterns = [
    path("plans/", PublicPlansAPIView.as_view()),
    path("pricing-config/", PublicPricingConfigAPIView.as_view(), name="billing-pricing-config"),
    path("overview/", BillingOverviewAPIView.as_view()),
    path("customer-session/", CustomerSessionAPIView.as_view()),
    path("complete-renewal/", CompleteRenewalAPIView.as_view()),
    path("cancel/", CancelSubscriptionAPIView.as_view()),
    path("resume/", ResumeSubscriptionAPIView.as_view()),
    path("webhook/", PolarWebhookAPIView.as_view()),
    path("select-plan/", SelectPlanAPIView.as_view()),
]