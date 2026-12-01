"""Clinic Vertical URL Configuration (/api/operations/clinic/)."""

from django.urls import path
from operations.clinic_ops_views import (
    ClinicAppointmentDetailAPIView,
    ClinicAppointmentsAPIView,
    ClinicDashboardLedgerAPIView,
    ClinicDoctorDetailAPIView,
    ClinicDoctorSlotsAPIView,
    ClinicDoctorsAPIView,
    ClinicInvoiceDetailAPIView,
    ClinicInvoicesAPIView,
    ClinicPatientDetailAPIView,
    ClinicPatientsAPIView,
    ClinicPrescriptionDetailAPIView,
    ClinicPrescriptionsAPIView,
    ClinicQueueSummaryAPIView,
    ClinicReportsAPIView,
    ClinicServiceDetailAPIView,
    ClinicServicesAPIView,
)

urlpatterns = [
    path("dashboard-ledger/", ClinicDashboardLedgerAPIView.as_view(), name="clinic-ops-dashboard-ledger"),
    path("reports/", ClinicReportsAPIView.as_view(), name="clinic-ops-reports"),
    path("doctors/", ClinicDoctorsAPIView.as_view(), name="clinic-ops-doctors"),
    path("doctors/<int:pk>/", ClinicDoctorDetailAPIView.as_view(), name="clinic-ops-doctor-detail"),
    path("doctors/<int:pk>/slots/", ClinicDoctorSlotsAPIView.as_view(), name="clinic-ops-doctor-slots"),
    path("services/", ClinicServicesAPIView.as_view(), name="clinic-ops-services"),
    path("services/<int:pk>/", ClinicServiceDetailAPIView.as_view(), name="clinic-ops-service-detail"),
    path("appointments/", ClinicAppointmentsAPIView.as_view(), name="clinic-ops-appointments"),
    path("appointments/<int:pk>/", ClinicAppointmentDetailAPIView.as_view(), name="clinic-ops-appointment-detail"),
    path("queue-summary/", ClinicQueueSummaryAPIView.as_view(), name="clinic-ops-queue-summary"),
    path("patients/", ClinicPatientsAPIView.as_view(), name="clinic-ops-patients"),
    path("patients/<int:pk>/", ClinicPatientDetailAPIView.as_view(), name="clinic-ops-patient-detail"),
    path("prescriptions/", ClinicPrescriptionsAPIView.as_view(), name="clinic-ops-prescriptions"),
    path("prescriptions/<int:pk>/", ClinicPrescriptionDetailAPIView.as_view(), name="clinic-ops-prescription-detail"),
    path("invoices/", ClinicInvoicesAPIView.as_view(), name="clinic-ops-invoices"),
    path("invoices/<int:pk>/", ClinicInvoiceDetailAPIView.as_view(), name="clinic-ops-invoice-detail"),
]
