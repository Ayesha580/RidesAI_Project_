import api from "./axiosClient";

export const operationsApi = {
  orderCatalog: () => api.get("/operations/orders/catalog/"),
  orders: (params = {}) => api.get("/operations/orders/", { params }),
  createOrder: (data) => api.post("/operations/orders/", data),
  updateOrderStatus: (id, status, note = "") => api.patch(`/operations/orders/${id}/status/`, { status, note }),
  assignOrder: (id, data) => api.post(`/operations/orders/${id}/assign/`, data),
  myDeliveries: () => api.get("/operations/deliveries/my/"),
  deliveries: () => api.get("/operations/deliveries/"),
  assignDelivery: (order_id, rider_id) => api.post("/operations/deliveries/assign/", { order_id, rider_id }),
  riders: () => api.get("/operations/deliveries/riders/"),
  agentSettings: () => api.get("/operations/agent/settings/"),
  updateAgentSettings: (data) => api.patch("/operations/agent/settings/", data),
  toggleAgentPause: (is_ai_paused) => api.post("/operations/agent/toggle-pause/", is_ai_paused !== undefined ? { is_ai_paused } : {}),
  chat: (data) => api.post("/operations/agent/chat/", data),
  conversations: () => api.get("/operations/agent/conversations/"),
  updateConversation: (data) => api.patch("/operations/agent/conversations/", data),
  whatsappConnectStatus: () => api.get("/operations/whatsapp/connect/"),
  whatsappConnectGenerate: () => api.post("/operations/whatsapp/connect/"),
  whatsappReconnect: () => api.post("/operations/whatsapp/reconnect/"),
  whatsappDisconnect: () => api.post("/operations/whatsapp/disconnect/"),
  autoAssignRider: (orderId) => api.post(`/operations/orders/${orderId}/auto-assign-rider/`),
  ownerAssistant: (data) => api.post("/operations/owner/assistant/", data),
};

export const dashboardApi = {
  getConversations: (params = {}) => api.get("/dashboard/conversations/", { params }),
  getConversationDetail: (conversationKey) => api.get(`/dashboard/conversations/${conversationKey}/`),
  sendConversationReply: (conversationKey, data) => api.post(`/dashboard/conversations/${conversationKey}/reply/`, data),
  getOrders: (params = {}) => api.get("/dashboard/orders/", { params }),
  updateOrderStatus: (orderId, data) => api.patch(`/dashboard/orders/${orderId}/status/`, data),
  autoAssignRider: (orderId) => api.post(`/dashboard/orders/${orderId}/auto-assign-rider/`),
  getOrderReceipt: (orderId, type = "invoice") => api.get(`/dashboard/orders/${orderId}/receipt/`, { params: { type } }),
  printOrderReceipt: (orderId, data) => api.post(`/dashboard/orders/${orderId}/print/`, data),
  getCalls: (params = {}) => api.get("/dashboard/calls/", { params }),
  getCallEvents: (callId) => api.get(`/dashboard/calls/${callId}/events/`),
};

export const kitchenApi = {
  getOrders: () => api.get("/kitchen/orders/"),
  updateOrderStatus: (orderId, status) => api.patch(`/kitchen/orders/${orderId}/status/`, { status }),
};

export const riderApi = {
  getOrders: () => api.get("/rider/orders/"),
  updateOrderStatus: (orderId, status) => api.patch(`/rider/orders/${orderId}/status/`, { status }),
};

export const pharmacyApi = {
  getBatches: (params = {}) => api.get("/pharmacy/batches/", { params }),
  createBatch: (data) => api.post("/pharmacy/batches/", data),
  updateBatch: (batchId, data) => api.patch(`/pharmacy/batches/${batchId}/`, data),
  deleteBatch: (batchId) => api.delete(`/pharmacy/batches/${batchId}/`),
  getPrescriptions: (params = {}) => api.get("/pharmacy/prescriptions/", { params }),
  createPrescription: (data) => api.post("/pharmacy/prescriptions/", data),
  updatePrescriptionStatus: (prescriptionId, data) =>
    api.patch(`/pharmacy/prescriptions/${prescriptionId}/status/`, data),
  // Pharmacy Module 1: Medicine Inventory & Batches (/api/operations/pharmacy/)
  listMedicines: (params = {}) => api.get("/operations/pharmacy/medicines/", { params }),
  getMedicine: (id) => api.get(`/operations/pharmacy/medicines/${id}/`),
  createMedicine: (data) => api.post("/operations/pharmacy/medicines/", data),
  updateMedicine: (id, data) => api.patch(`/operations/pharmacy/medicines/${id}/`, data),
  deleteMedicine: (id) => api.delete(`/operations/pharmacy/medicines/${id}/`),
  listMedicineBatches: (medicineId) => api.get(`/operations/pharmacy/medicines/${medicineId}/batches/`),
  addMedicineBatch: (medicineId, data) => api.post(`/operations/pharmacy/medicines/${medicineId}/batches/`, data),
  adjustBatch: (batchId, data) => api.patch(`/operations/pharmacy/batches/${batchId}/`, data),
  removeBatch: (batchId) => api.delete(`/operations/pharmacy/batches/${batchId}/`),
  getInventorySummary: () => api.get("/operations/pharmacy/inventory-summary/"),
  // Pharmacy Modules 2–4: Orders/POS, Rx Queue, Customers & Refills
  getDashboardSummary: (period = "7d") =>
    api.get("/operations/pharmacy/dashboard-summary/", { params: { period } }),
  getReports: (period = "30d") =>
    api.get("/operations/pharmacy/reports/", { params: { period } }),
  listOrders: (params = {}) => api.get("/operations/pharmacy/orders/", { params }),
  getOrder: (id) => api.get(`/operations/pharmacy/orders/${id}/`),
  createOrder: (data) => api.post("/operations/pharmacy/orders/", data),
  updateOrder: (id, data) => api.patch(`/operations/pharmacy/orders/${id}/`, data),
  listRxQueue: (params = {}) => api.get("/operations/pharmacy/prescriptions/", { params }),
  uploadRx: (data) => api.post("/operations/pharmacy/prescriptions/", data),
  reviewRx: (id, data) => api.post(`/operations/pharmacy/prescriptions/${id}/review/`, data),
  listCustomers: (params = {}) => api.get("/operations/pharmacy/customers/", { params }),
  getCustomer: (id) => api.get(`/operations/pharmacy/customers/${id}/`),
  createCustomer: (data) => api.post("/operations/pharmacy/customers/", data),
  updateCustomer: (id, data) => api.patch(`/operations/pharmacy/customers/${id}/`, data),
  deleteCustomer: (id) => api.delete(`/operations/pharmacy/customers/${id}/`),
  listRefills: (params = {}) => api.get("/operations/pharmacy/refills/", { params }),
  createRefill: (data) => api.post("/operations/pharmacy/refills/", data),
  updateRefill: (id, data) => api.patch(`/operations/pharmacy/refills/${id}/`, data),
  deleteRefill: (id) => api.delete(`/operations/pharmacy/refills/${id}/`),
};

export const clinicApi = {
  getDoctors: (params = {}) => api.get("/clinic/doctors/", { params }),
  createDoctor: (data) => api.post("/clinic/doctors/", data),
  updateDoctor: (id, data) => api.patch(`/clinic/doctors/${id}/`, data),
  deleteDoctor: (id) => api.delete(`/clinic/doctors/${id}/`),
  getPatients: (params = {}) => api.get("/clinic/patients/", { params }),
  createPatient: (data) => api.post("/clinic/patients/", data),
  updatePatient: (id, data) => api.patch(`/clinic/patients/${id}/`, data),
  deletePatient: (id) => api.delete(`/clinic/patients/${id}/`),
  getAppointments: (params = {}) => api.get("/clinic/appointments/", { params }),
  createAppointment: (data) => api.post("/clinic/appointments/", data),
  updateAppointmentStatus: (id, data) => api.patch(`/clinic/appointments/${id}/status/`, data),
  // Clinic Vertical Phase 1 (/api/operations/clinic/)
  getDashboardLedger: (date) =>
    api.get("/operations/clinic/dashboard-ledger/", { params: date ? { date } : {} }),
  getReports: (period = "30d") =>
    api.get("/operations/clinic/reports/", { params: { period } }),
  listDoctors: (params = {}) => api.get("/operations/clinic/doctors/", { params }),
  getDoctor: (id) => api.get(`/operations/clinic/doctors/${id}/`),
  getDoctorSlots: (doctorId, date) =>
    api.get(`/operations/clinic/doctors/${doctorId}/slots/`, { params: date ? { date } : {} }),
  addDoctor: (data) => api.post("/operations/clinic/doctors/", data),
  patchDoctor: (id, data) => api.patch(`/operations/clinic/doctors/${id}/`, data),
  removeDoctor: (id) => api.delete(`/operations/clinic/doctors/${id}/`),
  listServices: (params = {}) => api.get("/operations/clinic/services/", { params }),
  addService: (data) => api.post("/operations/clinic/services/", data),
  patchService: (id, data) => api.patch(`/operations/clinic/services/${id}/`, data),
  removeService: (id) => api.delete(`/operations/clinic/services/${id}/`),
  listAppointments: (params = {}) => api.get("/operations/clinic/appointments/", { params }),
  getAppointment: (id) => api.get(`/operations/clinic/appointments/${id}/`),
  bookAppointment: (data) => api.post("/operations/clinic/appointments/", data),
  patchAppointment: (id, data) => api.patch(`/operations/clinic/appointments/${id}/`, data),
  removeAppointment: (id) => api.delete(`/operations/clinic/appointments/${id}/`),
  getQueueSummary: (date) =>
    api.get("/operations/clinic/queue-summary/", { params: date ? { date } : {} }),
  // Clinic Vertical Phase 2: Patients 360, Prescriptions & Billing/Invoices
  listPatients: (params = {}) => api.get("/operations/clinic/patients/", { params }),
  getPatient360: (id) => api.get(`/operations/clinic/patients/${id}/`),
  addPatient: (data) => api.post("/operations/clinic/patients/", data),
  patchPatient: (id, data) => api.patch(`/operations/clinic/patients/${id}/`, data),
  removePatient: (id) => api.delete(`/operations/clinic/patients/${id}/`),
  listPrescriptions: (params = {}) => api.get("/operations/clinic/prescriptions/", { params }),
  getPrescription: (id) => api.get(`/operations/clinic/prescriptions/${id}/`),
  addPrescription: (data) => api.post("/operations/clinic/prescriptions/", data),
  patchPrescription: (id, data) => api.patch(`/operations/clinic/prescriptions/${id}/`, data),
  removePrescription: (id) => api.delete(`/operations/clinic/prescriptions/${id}/`),
  listInvoices: (params = {}) => api.get("/operations/clinic/invoices/", { params }),
  getInvoice: (id) => api.get(`/operations/clinic/invoices/${id}/`),
  addInvoice: (data) => api.post("/operations/clinic/invoices/", data),
  patchInvoice: (id, data) => api.patch(`/operations/clinic/invoices/${id}/`, data),
  removeInvoice: (id) => api.delete(`/operations/clinic/invoices/${id}/`),
};

export const retailApi = {
  getFulfillmentOrders: (params = {}) => api.get("/retail/fulfillment/", { params }),
  updateFulfillmentStatus: (orderId, data) => api.patch(`/retail/fulfillment/${orderId}/status/`, data),
  getReturns: (params = {}) => api.get("/retail/returns/", { params }),
  createReturn: (data) => api.post("/retail/returns/", data),
  updateReturnStatus: (id, data) => api.patch(`/retail/returns/${id}/status/`, data),
  getInventoryAlerts: () => api.get("/retail/inventory-alerts/"),
  // Retail Vertical Part 1 (/api/operations/retail/)
  listProducts: (params = {}) => api.get("/operations/retail/products/", { params }),
  getProduct: (id) => api.get(`/operations/retail/products/${id}/`),
  createProduct: (data) => api.post("/operations/retail/products/", data),
  updateProduct: (id, data) => api.patch(`/operations/retail/products/${id}/`, data),
  deleteProduct: (id) => api.delete(`/operations/retail/products/${id}/`),
  listOrders: (params = {}) => api.get("/operations/retail/orders/", { params }),
  getOrder: (id) => api.get(`/operations/retail/orders/${id}/`),
  createOrder: (data) => api.post("/operations/retail/orders/", data),
  updateOrder: (id, data) => api.patch(`/operations/retail/orders/${id}/`, data),
  deleteOrder: (id) => api.delete(`/operations/retail/orders/${id}/`),
  returnOrder: (id, data) => api.post(`/operations/retail/orders/${id}/return/`, data),
  listCustomers: (params = {}) => api.get("/operations/retail/customers/", { params }),
  getCustomer360: (id) => api.get(`/operations/retail/customers/${id}/`),
  createCustomer: (data) => api.post("/operations/retail/customers/", data),
  updateCustomer: (id, data) => api.patch(`/operations/retail/customers/${id}/`, data),
  deleteCustomer: (id) => api.delete(`/operations/retail/customers/${id}/`),
  getDashboardLedger: (date) =>
    api.get("/operations/retail/dashboard-ledger/", { params: date ? { date } : {} }),
  getReports: (period = "30d") =>
    api.get("/operations/retail/reports/", { params: { period } }),
};

export const groceryApi = {
  listProducts: (params = {}) => api.get("/operations/grocery/products/", { params }),
  getProduct: (id) => api.get(`/operations/grocery/products/${id}/`),
  createProduct: (data) => api.post("/operations/grocery/products/", data),
  updateProduct: (id, data) => api.patch(`/operations/grocery/products/${id}/`, data),
  deleteProduct: (id) => api.delete(`/operations/grocery/products/${id}/`),
  listOrders: (params = {}) => api.get("/operations/grocery/orders/", { params }),
  getOrder: (id) => api.get(`/operations/grocery/orders/${id}/`),
  createOrder: (data) => api.post("/operations/grocery/orders/", data),
  updateOrder: (id, data) => api.patch(`/operations/grocery/orders/${id}/`, data),
  deleteOrder: (id) => api.delete(`/operations/grocery/orders/${id}/`),
  listCustomers: (params = {}) => api.get("/operations/grocery/customers/", { params }),
  getCustomer360: (id) => api.get(`/operations/grocery/customers/${id}/`),
  createCustomer: (data) => api.post("/operations/grocery/customers/", data),
  updateCustomer: (id, data) => api.patch(`/operations/grocery/customers/${id}/`, data),
  deleteCustomer: (id) => api.delete(`/operations/grocery/customers/${id}/`),
  getDashboardLedger: (date) =>
    api.get("/operations/grocery/dashboard-ledger/", { params: date ? { date } : {} }),
  getReports: (period = "30d") =>
    api.get("/operations/grocery/reports/", { params: { period } }),
};

export const hospitalApi = {
  getSummary: () => api.get("/operations/hospital/summary/"),
  getDashboard: () => api.get("/operations/hospital/dashboard/"),
  listDepartments: (params = {}) => api.get("/operations/hospital/departments/", { params }),
  getDepartments: (params = {}) => api.get("/operations/hospital/departments/", { params }),
  createDepartment: (data) => api.post("/operations/hospital/departments/", data),
  updateDepartment: (id, data) => api.patch(`/operations/hospital/departments/${id}/`, data),
  deleteDepartment: (id) => api.delete(`/operations/hospital/departments/${id}/`),
  listWards: () => api.get("/operations/hospital/wards/"),
  createWard: (data) => api.post("/operations/hospital/wards/", data),
  updateWard: (id, data) => api.patch(`/operations/hospital/wards/${id}/`, data),
  deleteWard: (id) => api.delete(`/operations/hospital/wards/${id}/`),
  addBed: (wardId, data) => api.post(`/operations/hospital/wards/${wardId}/beds/`, data),
  updateBedStatus: (bedId, status) => api.patch(`/operations/hospital/beds/${bedId}/`, { status }),
  deleteBed: (bedId) => api.delete(`/operations/hospital/beds/${bedId}/`),
  admitBed: (bedId, data) => api.post(`/operations/hospital/beds/${bedId}/admit/`, data),
  dischargeBed: (bedId, data = {}) => api.post(`/operations/hospital/beds/${bedId}/discharge/`, data),
  listDoctors: (params = {}) => api.get("/operations/hospital/doctors/", { params }),
  createDoctor: (data) => api.post("/operations/hospital/doctors/", data),
  updateDoctor: (id, data) => api.patch(`/operations/hospital/doctors/${id}/`, data),
  deleteDoctor: (id) => api.delete(`/operations/hospital/doctors/${id}/`),
  updateDoctorStatus: (id, availability_status) =>
    api.post(`/operations/hospital/doctors/${id}/status/`, { availability_status }),
  getDoctorSlots: (doctorId, date) =>
    api.get(`/operations/hospital/doctors/${doctorId}/slots/`, { params: date ? { date } : {} }),
  listAppointments: (params = {}) => api.get("/operations/hospital/appointments/", { params }),
  createAppointment: (data) => api.post("/operations/hospital/appointments/", data),
  updateAppointment: (id, data) => api.patch(`/operations/hospital/appointments/${id}/`, data),
  deleteAppointment: (id) => api.delete(`/operations/hospital/appointments/${id}/`),
  updateAppointmentStatus: (id, data) =>
    api.post(
      `/operations/hospital/appointments/${id}/status/`,
      typeof data === "string" ? { status: data } : data
    ),
  getOpdQueue: (params = {}) => api.get("/operations/hospital/opd-queue/", { params }),
  listPatients: (params = {}) => api.get("/operations/hospital/patients/", { params }),
  getPatient: (id) => api.get(`/operations/hospital/patients/${id}/`),
  createPatient: (data) => api.post("/operations/hospital/patients/", data),
  updatePatient: (id, data) => api.patch(`/operations/hospital/patients/${id}/`, data),
  deletePatient: (id) => api.delete(`/operations/hospital/patients/${id}/`),
  listPrescriptions: (params = {}) => api.get("/operations/hospital/prescriptions/", { params }),
  getPrescription: (id) => api.get(`/operations/hospital/prescriptions/${id}/`),
  createPrescription: (data) => api.post("/operations/hospital/prescriptions/", data),
  updatePrescription: (id, data) => api.patch(`/operations/hospital/prescriptions/${id}/`, data),
  deletePrescription: (id) => api.delete(`/operations/hospital/prescriptions/${id}/`),
  listLabCatalog: (params = {}) => api.get("/operations/hospital/lab-catalog/", { params }),
  createLabCatalogItem: (data) => api.post("/operations/hospital/lab-catalog/", data),
  updateLabCatalogItem: (id, data) => api.patch(`/operations/hospital/lab-catalog/${id}/`, data),
  deleteLabCatalogItem: (id) => api.delete(`/operations/hospital/lab-catalog/${id}/`),
  listLabOrders: (params = {}) => api.get("/operations/hospital/lab-orders/", { params }),
  createLabOrder: (data) => api.post("/operations/hospital/lab-orders/", data),
  updateLabOrder: (id, data) => api.patch(`/operations/hospital/lab-orders/${id}/`, data),
  deleteLabOrder: (id) => api.delete(`/operations/hospital/lab-orders/${id}/`),
  submitLabResult: (id, data) => api.post(`/operations/hospital/lab-orders/${id}/result/`, data),
  getDashboardLedger: (date) =>
    api.get("/operations/hospital/dashboard-ledger/", { params: date ? { date } : {} }),
  getReports: (period = "30d") =>
    api.get("/operations/hospital/reports/", { params: { period } }),
  getReportsSummary: (params = {}) => api.get("/operations/hospital/reports/summary/", { params }),
  getLabBookings: (params = {}) => api.get("/operations/hospital/lab-bookings/", { params }),
  createLabBooking: (data) => api.post("/operations/hospital/lab-bookings/", data),
  updateLabBookingStatus: (id, data) => api.patch(`/operations/hospital/lab-bookings/${id}/status/`, data),
};

export const analyticsApi = {
  getOverview: (params = {}) => api.get("/operations/analytics/overview/", { params }),
  exportCsv: (params = {}) => api.get("/operations/analytics/export/csv/", { params, responseType: "blob" }),
};

export const notificationTemplatesApi = {
  list: () => api.get("/operations/notifications/templates/"),
  update: (eventType, data) => api.patch(`/operations/notifications/templates/${eventType}/`, data),
  reset: (eventType) => api.post(`/operations/notifications/templates/${eventType}/reset/`),
};

export const faqLearningApi = {
  listSuggestions: (params = {}) => api.get("/operations/faqs/suggestions/", { params }),
  approveSuggestion: (id, data) => api.post(`/operations/faqs/suggestions/${id}/approve/`, data),
  dismissSuggestion: (id) => api.post(`/operations/faqs/suggestions/${id}/dismiss/`),
  listFaqs: () => api.get("/operations/faqs/"),
  createFaq: (data) => api.post("/operations/faqs/", data),
  updateFaq: (id, data) => api.patch(`/operations/faqs/${id}/`, data),
  deleteFaq: (id) => api.delete(`/operations/faqs/${id}/`),
};

export const tablesApi = {
  list: (params = {}) => api.get("/operations/tables/", { params }),
  create: (data) => api.post("/operations/tables/", data),
  update: (id, data) => api.patch(`/operations/tables/${id}/`, data),
  remove: (id) => api.delete(`/operations/tables/${id}/`),
};

export const privacyApi = {
  getRetention: () => api.get("/operations/privacy/retention/"),
  updateRetention: (data) => api.patch("/operations/privacy/retention/", data),
  runPurge: (data = {}) => api.post("/operations/privacy/retention/run-purge/", data),
  listConsents: () => api.get("/operations/privacy/consents/"),
  recordConsent: (data) => api.post("/operations/privacy/consents/", data),
  eraseCustomer: (customer_phone_or_email) =>
    api.post("/operations/privacy/erase-customer/", { customer_phone_or_email }),
};

export const superAdminApi = {
  getOverview: () => api.get("/superadmin/overview/"),
  listCompanies: (params = {}) => api.get("/superadmin/companies/", { params }),
  updateCompanyStatus: (id, is_active, reason = "") =>
    api.patch(`/superadmin/companies/${id}/status/`, { is_active, reason }),
  updateCompanyFeatures: (id, data) =>
    api.patch(`/superadmin/companies/${id}/features/`, data),
  listAuditLogs: () => api.get("/superadmin/audit-logs/"),
};

export const attendanceApi = {
  getByDate: (date) => api.get("/operations/attendance/", { params: date ? { date } : {} }),
  mark: (data) => api.post("/operations/attendance/", data),
};

export const suppliersApi = {
  list: (params = {}) => api.get("/operations/suppliers/", { params }),
  create: (data) => api.post("/operations/suppliers/", data),
  update: (id, data) => api.patch(`/operations/suppliers/${id}/`, data),
  remove: (id) => api.delete(`/operations/suppliers/${id}/`),
};

export const restaurantDashboardApi = {
  getSummary: (period = "today") =>
    api.get("/operations/restaurant/dashboard-summary/", { params: { period } }),
};

export const restaurantKdsApi = {
  getTickets: (station = "all") =>
    api.get("/operations/restaurant/kds/", { params: { station } }),
  bumpOrder: (orderId) =>
    api.post(`/operations/restaurant/kds/${orderId}/bump/`),
};

export const customersApi = {
  lookup: (q) => api.get("/operations/customers/lookup/", { params: { q } }),
};

export const restaurantFloorApi = {
  getFloorPlan: () => api.get("/operations/restaurant/floor-plan/"),
  updateTableStatus: (tableId, status) =>
    api.post(`/operations/restaurant/tables/${tableId}/status/`, { status }),
  listReservations: (params = {}) =>
    api.get("/operations/restaurant/reservations/", { params }),
  createReservation: (data) =>
    api.post("/operations/restaurant/reservations/", data),
  updateReservation: (id, data) =>
    api.patch(`/operations/restaurant/reservations/${id}/`, data),
  deleteReservation: (id) =>
    api.delete(`/operations/restaurant/reservations/${id}/`),
  seatReservation: (id, table_id) =>
    api.post(`/operations/restaurant/reservations/${id}/seat/`, table_id ? { table_id } : {}),
  completeReservation: (id, table_status = "available") =>
    api.post(`/operations/restaurant/reservations/${id}/complete/`, { table_status }),
};

export const restaurantInventoryApi = {
  list: (params = {}) => api.get("/operations/restaurant/inventory/", { params }),
  create: (data) => api.post("/operations/restaurant/inventory/", data),
  update: (id, data) => api.patch(`/operations/restaurant/inventory/${id}/`, data),
  remove: (id) => api.delete(`/operations/restaurant/inventory/${id}/`),
  adjust: (id, data) => api.post(`/operations/restaurant/inventory/${id}/adjust/`, data),
  movements: (id) => api.get(`/operations/restaurant/inventory/${id}/movements/`),
  getRecipe: (catalogItemId) => api.get(`/operations/restaurant/recipes/${catalogItemId}/`),
  saveRecipe: (catalogItemId, ingredients) =>
    api.put(`/operations/restaurant/recipes/${catalogItemId}/`, { ingredients }),
};

export const restaurantDeliveryApi = {
  getBoard: (params = {}) => api.get("/operations/restaurant/deliveries/", { params }),
  updateSettings: (data) => api.patch("/operations/restaurant/deliveries/settings/", data),
  assignRider: (orderId, data) =>
    api.post(`/operations/restaurant/deliveries/${orderId}/assign/`, data),
  updateStatus: (orderId, status, note = "") =>
    api.post(`/operations/restaurant/deliveries/${orderId}/status/`, { status, note }),
  settleCod: (data) => api.post("/operations/restaurant/deliveries/settle-cod/", data),
};

export const restaurantCustomersApi = {
  list: (params = {}) => api.get("/operations/restaurant/customers/", { params }),
  getDetail: (phone) =>
    api.get(`/operations/restaurant/customers/${encodeURIComponent(phone)}/`),
  updateProfile: (phone, data) =>
    api.patch(`/operations/restaurant/customers/${encodeURIComponent(phone)}/`, data),
};

export const restaurantReportsApi = {
  getSummary: (params = {}) => api.get("/operations/restaurant/reports/", { params }),
  downloadCsv: (params = {}) =>
    api.get("/operations/restaurant/reports/export/", { params, responseType: "blob" }),
  listExpenses: (params = {}) => api.get("/operations/restaurant/expenses/", { params }),
  createExpense: (data) => api.post("/operations/restaurant/expenses/", data),
  deleteExpense: (id) => api.delete(`/operations/restaurant/expenses/${id}/`),
};

export const restaurantSuppliersApi = {
  list: () => api.get("/operations/restaurant/suppliers/"),
  create: (data) => api.post("/operations/restaurant/suppliers/", data),
  update: (id, data) => api.patch(`/operations/restaurant/suppliers/${id}/`, data),
  remove: (id) => api.delete(`/operations/restaurant/suppliers/${id}/`),
};


