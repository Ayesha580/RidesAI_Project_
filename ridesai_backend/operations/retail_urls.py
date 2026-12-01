"""
Retail / Store Platform URL Configuration.
"""

from django.urls import path
from operations.retail_views import (
    RetailFulfillmentAPIView,
    RetailFulfillmentStatusAPIView,
    RetailReturnsAPIView,
    RetailReturnStatusAPIView,
    RetailInventoryAlertsAPIView,
    RetailProductListCreateAPIView,
    RetailProductDetailAPIView,
    RetailOrderListCreateAPIView,
    RetailOrderDetailAPIView,
    RetailOrderReturnAPIView,
    RetailCustomerListCreateAPIView,
    RetailCustomerDetailAPIView,
    RetailDashboardLedgerAPIView,
    RetailReportsAPIView,
)

urlpatterns = [
    # Legacy fulfillment / returns / alerts (/api/retail/*)
    path("fulfillment/", RetailFulfillmentAPIView.as_view(), name="retail_fulfillment"),
    path("fulfillment/<int:order_id>/status/", RetailFulfillmentStatusAPIView.as_view(), name="retail_fulfillment_status"),
    path("returns/", RetailReturnsAPIView.as_view(), name="retail_returns"),
    path("returns/<int:pk>/status/", RetailReturnStatusAPIView.as_view(), name="retail_return_status"),
    path("inventory-alerts/", RetailInventoryAlertsAPIView.as_view(), name="retail_inventory_alerts"),
    # Retail Vertical Part 1 (/api/operations/retail/*)
    path("products/", RetailProductListCreateAPIView.as_view(), name="retail-products-list"),
    path("products/<int:pk>/", RetailProductDetailAPIView.as_view(), name="retail-products-detail"),
    path("orders/", RetailOrderListCreateAPIView.as_view(), name="retail-orders-list"),
    path("orders/<int:pk>/", RetailOrderDetailAPIView.as_view(), name="retail-orders-detail"),
    path("orders/<int:pk>/return/", RetailOrderReturnAPIView.as_view(), name="retail-orders-return"),
    path("customers/", RetailCustomerListCreateAPIView.as_view(), name="retail-customers-list"),
    path("customers/<int:pk>/", RetailCustomerDetailAPIView.as_view(), name="retail-customers-detail"),
    path("dashboard-ledger/", RetailDashboardLedgerAPIView.as_view(), name="retail-dashboard-ledger"),
    path("reports/", RetailReportsAPIView.as_view(), name="retail-reports"),
]
