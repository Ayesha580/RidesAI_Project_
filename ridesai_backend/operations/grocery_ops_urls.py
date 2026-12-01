"""Grocery / Supermarket Vertical URL Configuration (/api/operations/grocery/)."""

from django.urls import path
from operations.grocery_ops_views import (
    GroceryProductListCreateAPIView,
    GroceryProductDetailAPIView,
    GroceryOrderListCreateAPIView,
    GroceryOrderDetailAPIView,
    GroceryCustomerListCreateAPIView,
    GroceryCustomerDetailAPIView,
    GroceryDashboardLedgerAPIView,
    GroceryReportsAPIView,
)

urlpatterns = [
    path("products/", GroceryProductListCreateAPIView.as_view(), name="grocery-products-list"),
    path("products/<int:pk>/", GroceryProductDetailAPIView.as_view(), name="grocery-products-detail"),
    path("orders/", GroceryOrderListCreateAPIView.as_view(), name="grocery-orders-list"),
    path("orders/<int:pk>/", GroceryOrderDetailAPIView.as_view(), name="grocery-orders-detail"),
    path("customers/", GroceryCustomerListCreateAPIView.as_view(), name="grocery-customers-list"),
    path("customers/<int:pk>/", GroceryCustomerDetailAPIView.as_view(), name="grocery-customers-detail"),
    path("dashboard-ledger/", GroceryDashboardLedgerAPIView.as_view(), name="grocery-dashboard-ledger"),
    path("reports/", GroceryReportsAPIView.as_view(), name="grocery-reports"),
]
