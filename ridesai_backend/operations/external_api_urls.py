from django.urls import path

from .api_keys_views import (
    ExternalCatalogAPIView,
    ExternalCustomersAPIView,
    ExternalDispatchDetailAPIView,
    ExternalDispatchListCreateAPIView,
    ExternalMeAPIView,
    ExternalOrderDetailAPIView,
    ExternalOrderListCreateAPIView,
)

urlpatterns = [
    path("me/", ExternalMeAPIView.as_view(), name="external-me"),
    path("catalog/", ExternalCatalogAPIView.as_view(), name="external-catalog"),
    path("orders/", ExternalOrderListCreateAPIView.as_view(), name="external-orders-list"),
    path("orders/<int:pk>/", ExternalOrderDetailAPIView.as_view(), name="external-orders-detail"),
    path("dispatch/", ExternalDispatchListCreateAPIView.as_view(), name="external-dispatch-list"),
    path("dispatch/<int:pk>/", ExternalDispatchDetailAPIView.as_view(), name="external-dispatch-detail"),
    path("customers/", ExternalCustomersAPIView.as_view(), name="external-customers"),
]
