import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { pharmacyApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const STATUS_BADGE = {
  awaiting_rx: { bg: "#fef3c7", color: "#92400e", label: "Awaiting Rx" },
  rx_approved: { bg: "#dcfce7", color: "#166534", label: "Rx Approved" },
  rx_rejected: { bg: "#fee2e2", color: "#991b1b", label: "Rx Rejected" },
  pending: { bg: "#e0f2fe", color: "#075985", label: "Pending" },
  packed: { bg: "#ede9fe", color: "#5b21b6", label: "Packed" },
  out_for_delivery: { bg: "#ffedd5", color: "#9a3412", label: "Out for Delivery" },
  delivered: { bg: "#dcfce7", color: "#166534", label: "Delivered" },
  completed: { bg: "#dcfce7", color: "#166534", label: "Completed" },
  cancelled: { bg: "#f3f4f6", color: "#4b5563", label: "Cancelled" },
};

function formatTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("en-PK", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

export default function PharmacyDashboard({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const basePrefix = staff ? "/staff/m" : "/owner/m";
  const [summary, setSummary] = useState(null);
  const [recentOrders, setRecentOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadLiveOps = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [sumRes, ordRes] = await Promise.all([
        pharmacyApi.getDashboardSummary("today"),
        pharmacyApi.listOrders({}),
      ]);
      setSummary(sumRes.data);
      setRecentOrders((ordRes.data?.results || []).slice(0, 5));
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load live pharmacy operations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadLiveOps();
  }, [loadLiveOps]);

  const kpis = summary?.kpis || {};
  const lowAlerts = summary?.low_stock_alerts || [];
  const expAlerts = summary?.expiring_soon_alerts || [];

  return (
    <Layout title="Pharmacy Command Center">
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "8px 4px 36px" }}>
        {/* Header */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
            marginBottom: 18,
          }}
        >
          <div>
            <h1 style={{ margin: 0, fontSize: 22, fontWeight: 700, color: "#111827" }}>
              Live Pharmacy Command Center
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Today&apos;s live counter sales, pending Rx verifications, recent orders, and urgent stock alerts.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button
              type="button"
              onClick={loadLiveOps}
              style={{
                background: "#fff",
                color: "#111827",
                border: "1px solid #d1d5db",
                borderRadius: 9,
                padding: "8px 13px",
                fontSize: 12,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Refresh
            </button>
            <Link to={`${basePrefix}/reports`} style={quickActionStyle("#f3f4f6", "#111827")}>
              Analytics &amp; Reports →
            </Link>
          </div>
        </div>

        {/* Quick Action Bar */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e5e7eb",
            borderRadius: 14,
            padding: "12px 16px",
            marginBottom: 18,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 10,
          }}
        >
          <span style={{ fontSize: 12, fontWeight: 700, color: "#6b7280", textTransform: "uppercase", letterSpacing: 0.4 }}>
            Quick Actions
          </span>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <Link to={`${basePrefix}/orders`} style={quickActionStyle(ACCENT, "#111827")}>
              + New POS Sale
            </Link>
            <Link to={`${basePrefix}/prescriptions`} style={quickActionStyle("#fef3c7", "#92400e")}>
              Review Pending Rx ({kpis.awaiting_rx_count ?? 0})
            </Link>
            <Link to={`${basePrefix}/medicines`} style={quickActionStyle("#ede9fe", "#5b21b6")}>
              Add Medicine / Batch
            </Link>
            <Link to={`${basePrefix}/customers`} style={quickActionStyle("#e0f2fe", "#075985")}>
              View Customers
            </Link>
          </div>
        </div>

        {error && (
          <div
            style={{
              background: "#fef2f2",
              border: "1px solid #fecaca",
              color: "#991b1b",
              padding: "10px 14px",
              borderRadius: 10,
              marginBottom: 16,
              fontSize: 13,
            }}
          >
            {error}
          </div>
        )}

        {/* Today's Live KPIs */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(185px, 1fr))",
            gap: 14,
            marginBottom: 20,
          }}
        >
          {[
            { label: "Today's Revenue", value: formatMoney(kpis.total_revenue), accent: "#047857" },
            { label: "Today's Orders", value: kpis.total_orders ?? 0, accent: "#111827" },
            { label: "Pending Rx Queue", value: kpis.awaiting_rx_count ?? 0, accent: "#b45309" },
            { label: "Low Stock Items", value: kpis.low_stock_count ?? 0, accent: "#dc2626" },
            { label: "Expiring Soon (30d)", value: kpis.expiring_soon_count ?? 0, accent: "#ea580c" },
            { label: "Due Refills", value: kpis.upcoming_refills_count ?? 0, accent: "#7c3aed" },
          ].map((k) => (
            <div key={k.label} style={cardStyle}>
              <div style={{ fontSize: 12, fontWeight: 600, color: "#6b7280", marginBottom: 6 }}>{k.label}</div>
              <div style={{ fontSize: 23, fontWeight: 800, color: k.accent }}>
                {loading ? "—" : k.value}
              </div>
            </div>
          ))}
        </div>

        {/* Main Operational Grid: Recent Orders + Urgent Alerts */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "minmax(0, 1.45fr) minmax(300px, 1fr)",
            gap: 16,
            alignItems: "start",
          }}
        >
          {/* Live Recent Orders Feed */}
          <div style={cardStyle}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: "#111827" }}>
                Live Recent Orders
              </h2>
              <Link to={`${basePrefix}/orders`} style={{ fontSize: 12, color: "#6b7280", textDecoration: "none", fontWeight: 600 }}>
                Open All Orders →
              </Link>
            </div>
            {loading ? (
              <div style={{ padding: 28, textAlign: "center", color: "#9ca3af", fontSize: 13 }}>
                Loading live orders...
              </div>
            ) : recentOrders.length === 0 ? (
              <div style={{ padding: 28, textAlign: "center", color: "#9ca3af", fontSize: 13 }}>
                No orders yet today. Click &ldquo;+ New POS Sale&rdquo; to ring up a sale.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {recentOrders.map((ord) => {
                  const badge = STATUS_BADGE[ord.status] || {
                    bg: "#f3f4f6",
                    color: "#374151",
                    label: ord.status_label || ord.status,
                  };
                  return (
                    <div
                      key={ord.id}
                      style={{
                        border: "1px solid #f3f4f6",
                        borderRadius: 11,
                        padding: "11px 14px",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 12,
                        flexWrap: "wrap",
                      }}
                    >
                      <div>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <span style={{ fontWeight: 700, fontSize: 14, color: "#111827" }}>{ord.order_number}</span>
                          <span style={{ fontSize: 12, color: "#4b5563" }}>{ord.customer_name}</span>
                          <span style={{ fontSize: 11, color: "#9ca3af" }}>· {ord.source_label}</span>
                        </div>
                        <div style={{ fontSize: 12, color: "#6b7280", marginTop: 3 }}>
                          {(ord.items || []).map((it) => `${it.quantity}× ${it.medicine_name}`).join(", ") || "—"}
                        </div>
                        <div style={{ fontSize: 11, color: "#9ca3af", marginTop: 2 }}>
                          {formatTime(ord.created_at)}
                        </div>
                      </div>
                      <div style={{ textAlign: "right" }}>
                        <div style={{ fontWeight: 800, fontSize: 14, color: "#111827", marginBottom: 4 }}>
                          {formatMoney(ord.total_amount)}
                        </div>
                        <span
                          style={{
                            display: "inline-block",
                            padding: "3px 9px",
                            borderRadius: 999,
                            fontSize: 11,
                            fontWeight: 700,
                            background: badge.bg,
                            color: badge.color,
                          }}
                        >
                          {badge.label}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right Column: Urgent Low-Stock & Expiring-Soon Alerts */}
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div style={cardStyle}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: "#991b1b" }}>
                  Urgent Low-Stock Alerts
                </h2>
                <Link to={`${basePrefix}/medicines`} style={{ fontSize: 12, color: "#6b7280", textDecoration: "none" }}>
                  Restock →
                </Link>
              </div>
              {lowAlerts.length === 0 ? (
                <div style={{ color: "#047857", fontSize: 13 }}>All medicines are above reorder levels.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {lowAlerts.map((a) => (
                    <div
                      key={a.id}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        padding: "8px 10px",
                        background: "#fef2f2",
                        borderRadius: 9,
                        fontSize: 13,
                      }}
                    >
                      <div>
                        <div style={{ fontWeight: 700, color: "#111827" }}>{a.brand_name}</div>
                        <div style={{ fontSize: 11, color: "#6b7280" }}>SKU: {a.sku}</div>
                      </div>
                      <span style={{ fontWeight: 800, color: "#dc2626" }}>
                        {a.total_stock} / {a.reorder_level}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div style={cardStyle}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: "#9a3412" }}>
                  Expiring Within 30 Days
                </h2>
                <Link to={`${basePrefix}/reports`} style={{ fontSize: 12, color: "#6b7280", textDecoration: "none" }}>
                  Risk Report →
                </Link>
              </div>
              {expAlerts.length === 0 ? (
                <div style={{ color: "#047857", fontSize: 13 }}>No active batches expiring in the next 30 days.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {expAlerts.map((e) => (
                    <div
                      key={e.id}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        padding: "8px 10px",
                        background: "#fff7ed",
                        borderRadius: 9,
                        fontSize: 13,
                      }}
                    >
                      <div>
                        <div style={{ fontWeight: 700, color: "#111827" }}>{e.medicine_name}</div>
                        <div style={{ fontSize: 11, color: "#6b7280" }}>
                          Batch {e.batch_number} · {e.quantity_available} units
                        </div>
                      </div>
                      <span style={{ fontWeight: 800, color: "#ea580c", fontSize: 12 }}>
                        {e.days_left}d left
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </Layout>
  );
}

const cardStyle = {
  background: "#fff",
  border: "1px solid #e5e7eb",
  borderRadius: 14,
  padding: 18,
  boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
};

const quickActionStyle = (bg, color) => ({
  background: bg,
  color,
  textDecoration: "none",
  borderRadius: 9,
  padding: "8px 14px",
  fontSize: 12,
  fontWeight: 700,
});
