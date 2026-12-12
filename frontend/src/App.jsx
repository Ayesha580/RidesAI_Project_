// src/App.jsx
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { useAuth } from "./context/AuthContext";
import { AuthOnly, Guard, SuperAdminGuard, Loading, homeFor } from "./components/Guards";
import Catalog from "./components/catalog/Catalog";
import { moduleIcon, moduleLabel } from "./constants/modules";
// public / shared
import AccountSuspended from "./pages/AccountSuspended";
import AdminCompanies from "./pages/AdminCompanies";
import AdminLogin from "./pages/AdminLogin";
import SuperAdminDashboard from "./pages/SuperAdminDashboard";
import Billing from "./pages/Billing";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import PaymentSuccess from "./pages/PaymentSuccess";
import PendingApproval from "./pages/PendingApproval";
import Register from "./pages/Register";
import VerifyEmail from "./pages/VerifyEmail";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import OwnerSettings from "./owner/pages/OwnerSettings";

// owner
import OwnerDashboard from "./owner/pages/OwnerDashboard";
import OwnerIntegrationsPage from "./owner/pages/OwnerIntegrationsPage";
import OwnerDispatchPage from "./owner/pages/OwnerDispatchPage";
import OwnerCRMPage from "./owner/pages/OwnerCRMPage";
import OwnerEMSPage from "./owner/pages/OwnerEMSPage";
import EnterpriseCopilotPage from "./owner/pages/EnterpriseCopilotPage";
import OwnerRoles from "./owner/pages/OwnerRoles";
import OwnerStaff from "./owner/pages/OwnerStaff";
import OwnerLayout from "./owner/components/OwnerLayout";

// staff
import StaffDashboard from "./staff/pages/StaffDashboard";
import StaffLayout from "./staff/components/StaffLayout";
import SelectPlan from "./pages/SelectPlan";
import Checkout from "./pages/Checkout";
import Features from "./pages/Features";
import How from "./pages/Howitworks";
import Industries from "./pages/Industries";
import Businesses from "./pages/Businesses";
import Pricing from "./pages/Plans";
import AboutPage from "./pages/AboutPage";

import OrdersDashboard from "./operations/OrdersDashboard";
import RiderDeliveries from "./operations/RiderDeliveries";
import AgentConsole from "./operations/AgentConsole";
import AgentConversations from "./operations/AgentConversations";
import CallsDashboard from "./operations/CallsDashboard";
import PublicAgentPage from "./operations/PublicAgentPage";
import DeliveriesDashboard from "./operations/DeliveriesDashboard";
import WhatsAppSettings from "./operations/components/agent-settings/WhatsAppSettings";
import KnowledgeBaseForm from "./operations/components/agent-settings/KnowledgeBaseForm";
import KitchenDashboard from "./operations/KitchenDashboard";
import RiderDashboard from "./operations/RiderDashboard";
import PharmacyPrescriptions from "./operations/PharmacyPrescriptions";
import PharmacyBatches from "./operations/PharmacyBatches";
import PharmacyInventory from "./operations/PharmacyInventory";
import PharmacyOrdersPOS from "./operations/PharmacyOrdersPOS";
import PharmacyRxQueue from "./operations/PharmacyRxQueue";
import PharmacyCustomers from "./operations/PharmacyCustomers";
import PharmacyReports from "./operations/PharmacyReports";
import ClinicAppointments from "./operations/ClinicAppointments";
import ClinicBilling from "./operations/ClinicBilling";
import ClinicDoctors from "./operations/ClinicDoctors";
import ClinicDoctorsServices from "./operations/ClinicDoctorsServices";
import ClinicPatients from "./operations/ClinicPatients";
import ClinicPrescriptions from "./operations/ClinicPrescriptions";
import ClinicReports from "./operations/ClinicReports";
import HospitalDashboard from "./operations/HospitalDashboard";
import HospitalDepartmentsWards from "./operations/HospitalDepartmentsWards";
import HospitalDoctorsDirectory from "./operations/HospitalDoctorsDirectory";
import HospitalAppointments from "./operations/HospitalAppointments";
import HospitalPatients from "./operations/HospitalPatients";
import HospitalPrescriptions from "./operations/HospitalPrescriptions";
import HospitalLabTests from "./operations/HospitalLabTests";
import HospitalReports from "./operations/HospitalReports";
import AnalyticsReports from "./operations/AnalyticsReports";
import NotificationSettings from "./operations/NotificationSettings";
import TablesFloorPlan from "./operations/TablesFloorPlan";
import RestaurantReservations from "./operations/RestaurantReservations";
import RestaurantInventoryRecipes from "./operations/RestaurantInventoryRecipes";
import RestaurantDeliveriesDispatch from "./operations/RestaurantDeliveriesDispatch";
import RestaurantCustomersCRM from "./operations/RestaurantCustomersCRM";
import RestaurantReportsAnalytics from "./operations/RestaurantReportsAnalytics";
import PrivacyComplianceSettings from "./operations/PrivacyComplianceSettings";
import StaffAttendance from "./operations/StaffAttendance";
import SuppliersManagement from "./operations/SuppliersManagement";
import RetailFulfillment from "./operations/RetailFulfillment";
import RetailReturns from "./operations/RetailReturns";
import RetailCatalog from "./operations/RetailCatalog";
import RetailOrdersPOS from "./operations/RetailOrdersPOS";
import RetailCustomers from "./operations/RetailCustomers";
import RetailReports from "./operations/RetailReports";
import GroceryInventory from "./operations/GroceryInventory";
import GroceryOrdersPOS from "./operations/GroceryOrdersPOS";
import GroceryCustomers from "./operations/GroceryCustomers";
import GroceryReports from "./operations/GroceryReports";

function Home() {
  const { user, loading } = useAuth();
  if (loading) return <Loading />;
  if (!user) return <Landing />;
  return <Navigate to={homeFor(user)} replace />;
}
function isRestaurantUser(user) {
  const t = String(user?.business_type || "").toLowerCase();
  const l = String(user?.business_label || "").toLowerCase();
  return ["restaurant", "cafe", "café", "food", "bakery", "fast food", "hotel"].some(
    (h) => t.includes(h) || l.includes(h)
  );
}

function isHospitalUser(user) {
  const t = String(user?.business_type || "").toLowerCase();
  const l = String(user?.business_label || "").toLowerCase();
  return t.includes("hospital") || l.includes("hospital");
}

function isPharmacyUser(user) {
  const t = String(user?.business_type || "").toLowerCase();
  const l = String(user?.business_label || "").toLowerCase();
  return ["pharmacy", "pharma", "chemist"].some((h) => t.includes(h) || l.includes(h));
}

function isClinicUser(user) {
  if (isHospitalUser(user)) return false;
  const t = String(user?.business_type || "").toLowerCase();
  const l = String(user?.business_label || "").toLowerCase();
  return ["clinic", "polyclinic", "dental", "physio"].some((h) => t.includes(h) || l.includes(h));
}

function isRetailUser(user) {
  if (isHospitalUser(user) || isClinicUser(user) || isPharmacyUser(user) || isRestaurantUser(user)) return false;
  const t = String(user?.business_type || "").toLowerCase();
  const l = String(user?.business_label || "").toLowerCase();
  return ["retail", "shop", "boutique", "clothing", "electronics"].some((h) => t.includes(h) || l.includes(h));
}

function isGroceryUser(user) {
  if (isHospitalUser(user) || isClinicUser(user) || isPharmacyUser(user) || isRestaurantUser(user) || isRetailUser(user)) {
    return false;
  }
  const t = String(user?.business_type || "").toLowerCase();
  const l = String(user?.business_label || "").toLowerCase();
  return ["grocery", "general store", "mart", "supermarket", "kiryana"].some((h) => t.includes(h) || l.includes(h));
}

function OwnerModulePage() {
  const { user } = useAuth();
  const { moduleKey } = useParams();
  if (moduleKey === "deliveries" && isRestaurantUser(user)) return <RestaurantDeliveriesDispatch />;
  if (moduleKey === "customers" && isRestaurantUser(user)) return <RestaurantCustomersCRM />;
  if (moduleKey === "customers" && isPharmacyUser(user)) return <PharmacyCustomers />;
  if (moduleKey === "customers" && isRetailUser(user)) return <RetailCustomers />;
  if (moduleKey === "customers" && isGroceryUser(user)) return <GroceryCustomers />;
  if ((moduleKey === "products" || moduleKey === "inventory") && isRetailUser(user)) return <RetailCatalog />;
  if ((moduleKey === "products" || moduleKey === "inventory") && isGroceryUser(user)) return <GroceryInventory />;
  if (moduleKey === "stock_alerts" && isGroceryUser(user)) return <GroceryInventory defaultAlertFilter="low_stock" />;
  if ((moduleKey === "orders" || moduleKey === "pos") && isRetailUser(user)) return <RetailOrdersPOS />;
  if ((moduleKey === "orders" || moduleKey === "pos") && isGroceryUser(user)) return <GroceryOrdersPOS />;
  if (moduleKey === "orders" && isPharmacyUser(user)) return <PharmacyOrdersPOS />;
  if (moduleKey === "orders" || moduleKey === "deliveries") return <OrdersDashboard />;
  if (moduleKey === "inventory" && isRestaurantUser(user)) return <RestaurantInventoryRecipes />;
  if ((moduleKey === "medicines" || moduleKey === "inventory") && isPharmacyUser(user)) {
    return <PharmacyInventory />;
  }
  if (moduleKey === "calls") return <CallsDashboard />;
  if (moduleKey === "prescriptions") {
    if (isHospitalUser(user)) return <HospitalPrescriptions />;
    if (isPharmacyUser(user)) return <PharmacyRxQueue />;
    return isClinicUser(user) ? <ClinicPrescriptions /> : <PharmacyPrescriptions />;
  }
  if ((moduleKey === "billing" || moduleKey === "invoices") && isClinicUser(user)) {
    return <ClinicBilling />;
  }
  if (moduleKey === "expiry_tracking") return <PharmacyBatches />;
  if (moduleKey === "departments") return <HospitalDepartmentsWards />;
  if (moduleKey === "lab_tests" || moduleKey === "lab-tests") {
    return isHospitalUser(user) ? <HospitalLabTests /> : <HospitalDashboard defaultTab="lab_tests" />;
  }
  if (moduleKey === "reports") {
    if (isHospitalUser(user)) return <HospitalReports />;
    if (isPharmacyUser(user)) return <PharmacyReports />;
    if (isClinicUser(user)) return <ClinicReports />;
    if (isRetailUser(user)) return <RetailReports />;
    if (isGroceryUser(user)) return <GroceryReports />;
    return isRestaurantUser(user) ? <RestaurantReportsAnalytics /> : <AnalyticsReports />;
  }
  if (moduleKey === "tables") return <TablesFloorPlan />;
  if (moduleKey === "reservations") return <RestaurantReservations />;
  if (moduleKey === "attendance") return <StaffAttendance />;
  if (moduleKey === "suppliers") return <SuppliersManagement />;
  if (moduleKey === "appointments") {
    return isHospitalUser(user) ? <HospitalAppointments /> : <ClinicAppointments />;
  }
  if (moduleKey === "doctors") {
    if (isHospitalUser(user)) return <HospitalDoctorsDirectory />;
    return isClinicUser(user) ? <ClinicDoctorsServices /> : <ClinicDoctors />;
  }
  if (moduleKey === "services" && isClinicUser(user)) {
    return <ClinicDoctorsServices defaultTab="services" />;
  }
  if (moduleKey === "patients") {
    return isHospitalUser(user) ? <HospitalPatients /> : <ClinicPatients />;
  }
  if (moduleKey === "fulfillment") return <RetailFulfillment />;
  if (moduleKey === "returns") return <RetailReturns />;
  return (
    <OwnerLayout title={moduleLabel(moduleKey)}>
      <Catalog moduleKey={moduleKey} />
    </OwnerLayout>
  );
}
function ModuleGuard({ children }) {
  const { user, loading } = useAuth();
  const { moduleKey } = useParams();
  if (loading) return <Loading />;
  if (!user) return <Navigate to="/login" replace />;
  const roleNameLower = String(user?.role_name || "").toLowerCase();
  const isPacker = roleNameLower.includes("packer");
  if (isPacker && ["fulfillment", "orders"].includes(moduleKey)) {
    return children;
  }
  return user?.modules?.includes(moduleKey) ? children : <Navigate to="/staff/dashboard" replace />;
}

function StaffModulePage() {
  const { user } = useAuth();
  const { moduleKey } = useParams();
  if ((moduleKey === "products" || moduleKey === "inventory") && isRetailUser(user)) return <RetailCatalog staff />;
  if ((moduleKey === "products" || moduleKey === "inventory") && isGroceryUser(user)) return <GroceryInventory staff />;
  if (moduleKey === "stock_alerts" && isGroceryUser(user)) return <GroceryInventory staff defaultAlertFilter="low_stock" />;
  if ((moduleKey === "orders" || moduleKey === "pos") && isRetailUser(user)) return <RetailOrdersPOS staff />;
  if ((moduleKey === "orders" || moduleKey === "pos") && isGroceryUser(user)) return <GroceryOrdersPOS staff />;
  if (moduleKey === "customers" && isRetailUser(user)) return <RetailCustomers staff />;
  if (moduleKey === "customers" && isGroceryUser(user)) return <GroceryCustomers staff />;
  if (moduleKey === "orders" && isPharmacyUser(user)) return <PharmacyOrdersPOS staff />;
  if (moduleKey === "orders") return <OrdersDashboard staff />;
  if (moduleKey === "inventory" && isRestaurantUser(user)) return <RestaurantInventoryRecipes staff />;
  if ((moduleKey === "medicines" || moduleKey === "inventory") && isPharmacyUser(user)) {
    return <PharmacyInventory staff />;
  }
  if (moduleKey === "deliveries") {
    return isRestaurantUser(user) ? <RestaurantDeliveriesDispatch staff /> : <DeliveriesDashboard />;
  }
  if (moduleKey === "customers" && isRestaurantUser(user)) return <RestaurantCustomersCRM staff />;
  if (moduleKey === "customers" && isPharmacyUser(user)) return <PharmacyCustomers staff />;
  if (moduleKey === "my_deliveries") return <RiderDeliveries />;
  if (moduleKey === "prescriptions") {
    if (isHospitalUser(user)) return <HospitalPrescriptions staff />;
    if (isPharmacyUser(user)) return <PharmacyRxQueue staff />;
    return isClinicUser(user) ? <ClinicPrescriptions staff /> : <PharmacyPrescriptions staff />;
  }
  if ((moduleKey === "billing" || moduleKey === "invoices") && isClinicUser(user)) {
    return <ClinicBilling staff />;
  }
  if (moduleKey === "expiry_tracking") return <PharmacyBatches staff />;
  if (moduleKey === "departments") return <HospitalDepartmentsWards staff />;
  if (moduleKey === "lab_tests" || moduleKey === "lab-tests") {
    return isHospitalUser(user) ? <HospitalLabTests staff /> : <HospitalDashboard staff defaultTab="lab_tests" />;
  }
  if (moduleKey === "reports") {
    if (isHospitalUser(user)) return <HospitalReports staff />;
    if (isPharmacyUser(user)) return <PharmacyReports staff />;
    if (isClinicUser(user)) return <ClinicReports staff />;
    if (isRetailUser(user)) return <RetailReports staff />;
    if (isGroceryUser(user)) return <GroceryReports staff />;
    return isRestaurantUser(user) ? <RestaurantReportsAnalytics staff /> : <AnalyticsReports staff />;
  }
  if (moduleKey === "tables") return <TablesFloorPlan staff />;
  if (moduleKey === "reservations") return <RestaurantReservations staff />;
  if (moduleKey === "attendance") return <StaffAttendance staff />;
  if (moduleKey === "suppliers") return <SuppliersManagement staff />;
  if (moduleKey === "appointments") {
    return isHospitalUser(user) ? <HospitalAppointments staff /> : <ClinicAppointments staff />;
  }
  if (moduleKey === "doctors") {
    if (isHospitalUser(user)) return <HospitalDoctorsDirectory staff />;
    return isClinicUser(user) ? <ClinicDoctorsServices staff /> : <ClinicDoctors staff />;
  }
  if (moduleKey === "services" && isClinicUser(user)) {
    return <ClinicDoctorsServices staff defaultTab="services" />;
  }
  if (moduleKey === "patients") {
    return isHospitalUser(user) ? <HospitalPatients staff /> : <ClinicPatients staff />;
  }
  if (moduleKey === "fulfillment") return <RetailFulfillment staff />;
  if (moduleKey === "returns") return <RetailReturns staff />;
  if (["products", "menu", "medicines", "services"].includes(moduleKey)) return <StaffLayout title={moduleLabel(moduleKey)}><Catalog moduleKey={moduleKey} /></StaffLayout>;
  return (
    <StaffLayout title={moduleLabel(moduleKey)}>
      <div className="ad-empty">
        <span>{moduleIcon(moduleKey)}</span>
        <h3>{moduleLabel(moduleKey)}</h3>
        <p>This page is coming soon.</p>
      </div>
    </StaffLayout>
  );
}
export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/login" element={<Login />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password/:uid/:token" element={<ResetPassword />} />
      <Route path="/register" element={<Register />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/admin-login" element={<AdminLogin />} />
      <Route path="/select-plan" element={<SelectPlan />} />
      <Route path="/checkout" element={<Checkout />} />
      {/* <Route path="/select-plan" element={<AuthOnly><SelectPlan /></AuthOnly>} />
      <Route path="/checkout" element={<AuthOnly><Checkout /></AuthOnly>} /> */}
      <Route path="/pending-approval" element={<AuthOnly><PendingApproval /></AuthOnly>} />
      <Route path="/account-suspended" element={<AuthOnly><AccountSuspended /></AuthOnly>} />
      <Route path="/payment-success" element={<AuthOnly><PaymentSuccess /></AuthOnly>} />
      <Route path="/billing" element={<AuthOnly><Billing /></AuthOnly>} />
      <Route path="/features" element={<Features />} />
      <Route path="/how" element={<How />} />
      <Route path="/industries" element={<Industries />} />
      <Route path="/businesses" element={<Businesses />} />
      <Route path="/pricing" element={<Pricing />} />
      <Route path="/about" element={<AboutPage />} />
      <Route path="/admin/dashboard" element={<Guard roles={["superadmin"]}><AdminCompanies /></Guard>} />
      <Route path="/superadmin" element={<SuperAdminGuard><SuperAdminDashboard /></SuperAdminGuard>} />

      <Route path="/owner/dashboard" element={<Guard roles={["owner"]}><OwnerDashboard /></Guard>} />
      <Route path="/owner/staff" element={<Guard roles={["owner"]}><OwnerStaff /></Guard>} />
      <Route path="/owner/roles" element={<Guard roles={["owner"]}><OwnerRoles /></Guard>} />

      <Route
        path="/owner/m/:moduleKey"
        element={
          <Guard roles={["owner"]}>
            <OwnerModulePage />
          </Guard>
        }
      />

      <Route path="/agent/:publicId" element={<PublicAgentPage />} />

      {["ai-agent", "conversations", "calls", "knowledge", "channels", "whatsapp"].map((p) => (
        <Route
          key={p}
          path={`/owner/${p}`}
          element={
            <Guard roles={["owner"]}>
              {p === "ai-agent" ? (
                <AgentConsole />
              ) : p === "conversations" ? (
                <AgentConversations />
              ) : p === "calls" ? (
                <CallsDashboard />
              ) : p === "knowledge" ? (
                <KnowledgeBaseForm />
              ) : (
                <WhatsAppSettings />
              )}
            </Guard>
          }
        />
      ))}

      <Route
        path="/owner/catalog"
        element={
          <Guard roles={["owner"]}>
            <OwnerLayout title="Catalog">
              <Catalog />
            </OwnerLayout>
          </Guard>
        }
      />
      <Route path="/owner/settings" element={<AuthOnly><OwnerSettings /></AuthOnly>} />
      <Route path="/owner/integrations" element={<Guard roles={["owner"]}><OwnerIntegrationsPage /></Guard>} />
      <Route path="/owner/dispatch" element={<Guard roles={["owner"]}><OwnerDispatchPage /></Guard>} />
      <Route path="/owner/crm" element={<Guard roles={["owner"]}><OwnerCRMPage /></Guard>} />
      <Route path="/owner/ems" element={<Guard roles={["owner"]}><OwnerEMSPage /></Guard>} />
      <Route path="/owner/enterprise-copilot" element={<Guard roles={["owner"]}><EnterpriseCopilotPage /></Guard>} />
      <Route path="/owner/analytics" element={<Guard roles={["owner"]}><AnalyticsReports /></Guard>} />
      <Route path="/owner/reports" element={<Guard roles={["owner"]}><AnalyticsReports /></Guard>} />
      <Route path="/owner/notifications" element={<Guard roles={["owner"]}><NotificationSettings /></Guard>} />
      <Route path="/owner/privacy" element={<Guard roles={["owner"]}><PrivacyComplianceSettings /></Guard>} />
      <Route path="/owner/attendance" element={<Guard roles={["owner"]}><StaffAttendance /></Guard>} />
      <Route path="/owner/suppliers" element={<Guard roles={["owner"]}><SuppliersManagement /></Guard>} />
      <Route path="/owner/billing" element={<Navigate to="/owner/settings?tab=billing" replace />} />
      <Route path="/owner/tables" element={<Navigate to="/owner/m/tables" replace />} />
      <Route path="/owner/reservations" element={<Navigate to="/owner/m/reservations" replace />} />
      <Route path="/owner/orders" element={<Navigate to="/owner/m/orders" replace />} />

      <Route path="/staff/dashboard" element={<Guard roles={["staff"]}><StaffDashboard /></Guard>} />
      <Route path="/kitchen/dashboard" element={<Guard roles={["kitchen", "owner"]}><KitchenDashboard /></Guard>} />
      <Route path="/rider/dashboard" element={<Guard roles={["rider", "owner"]}><RiderDashboard /></Guard>} />
      <Route
        path="/staff/:moduleKey"
        element={
          <Guard roles={["staff"]}>
            <ModuleGuard><StaffModulePage /></ModuleGuard>
          </Guard>
        }
      />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}