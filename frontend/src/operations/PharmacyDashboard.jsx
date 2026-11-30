import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { pharmacyApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const PERIODS = [
  { key: "today", label: "Today" },
  { key: "7d", label: "7 Days" },
  { key: "30d", label: "30 Days" },
];

const SOURCE_META = {
  pos: { label: "POS Counter", color: "#e44fe4" },
  whatsapp: { label: "WhatsApp AI", color: "#16a34a" },
  web_agent: { label: "Web Voice AI", color: "#7c3aed" },
  dashboard: { label: "Dashboard", color: "#0284c7" },
};

function formatMoney(v) {
  return `Rs. ${Number(v || 0).toLocaleString("en-PK", { maximumFractionDigits: 0 })}`;
}

export default function PharmacyDashboard({ staff = false, title = "Pharmacy Dashboard & Reports" }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const basePrefix = staff ? "/staff/m" : "/owner/m";
  const [period, setPeriod] = useState("7d");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await pharmacyApi.getDashboardSummary(period);
      setData(res.data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load pharmacy dashboard summary.");
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const kpis = data?.kpis || {};
  const daily = data?.daily_sales || [];
  const topMeds = data?.top_selling_medicines || [];
  const bySource = data?.orders_by_source || {};
  const lowAlerts = data?.low_stock_alerts || [];
  const expAlerts = data?.expiring_soon_alerts || [];

  const maxRev = Math.max(100, ...daily.map((d) => Number(d.revenue || 0)));
  const totalSourceOrders = Object.values(bySource).reduce((a, b) => a + Number(b || 0), 0);

  return (
    <Layout title={title}>
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "8px 4px 36px" }}>
        {/* Header + Period Selector + Quick Links */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
            marginBottom: 20,
          }}
        >
          <div>
            <h1 style={{ margin: 0, fontSize: 22, fontWeight: 700, color: "#111827" }}>
              Pharmacy Overview &amp; Analytics
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Real-time revenue, FIFO inventory alerts, Rx verification queue, and AI channel performance.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <div style={{ display: "flex", background: "#fff", border: "1px solid #e5e7eb", borderRadius: 10, padding: 3 }}>
              {PERIODS.map((p) => {
                const active = period === p.key;
                return (
                  <button
                    key={p.key}
                    type="button"
                    onClick={() => setPeriod(p.key)}
                    style={{
                      padding: "6px 13px",
                      borderRadius: 8,
                      border: "none",
                      background: active ? ACCENT : "transparent",
                      color: "#111827",
                      fontWeight: active ? 700 : 500,
                      fontSize: 12,
                      cursor: "pointer",
                    }}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>
            <Link to={`${basePrefix}/orders`} style={quickLinkStyle(ACCENT, "#111827")}>
              Open POS
            </Link>
            <Link to={`${basePrefix}/prescriptions`} style={quickLinkStyle("#fef3c7", "#92400e")}>
              Rx Queue
            </Link>
            <Link to={`${basePrefix}/medicines`} style={quickLinkStyle("#f3f4f6", "#111827")}>
              Inventory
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

        {/* KPI Cards */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(185px, 1fr))",
            gap: 14,
            marginBottom: 20,
          }}
        >
          {[
            { label: "Total Revenue", value: formatMoney(kpis.total_revenue), accent: "#047857" },
            { label: "Total Orders", value: kpis.total_orders ?? 0, accent: "#111827" },
            { label: "Awaiting Rx", value: kpis.awaiting_rx_count ?? 0, accent: "#b45309" },
            { label: "Low Stock Items", value: kpis.low_stock_count ?? 0, accent: "#dc2626" },
            { label: "Expiring (30d)", value: kpis.expiring_soon_count ?? 0, accent: "#ea580c" },
            { label: "Upcoming Refills", value: kpis.upcoming_refills_count ?? 0, accent: "#7c3aed" },
          ].map((k) => (
            <div key={k.label} style={cardStyle}>
              <div style={{ fontSize: 12, fontWeight: 600, color: "#6b7280", marginBottom: 6 }}>{k.label}</div>
              <div style={{ fontSize: 23, fontWeight: 800, color: k.accent }}>
                {loading ? "—" : k.value}
              </div>
            </div>
          ))}
        </div>

        {/* Main Charts Row */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))",
            gap: 16,
            marginBottom: 20,
          }}
        >
          {/* Daily Sales Trend */}
          <div style={cardStyle}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: "#111827" }}>
                Daily Revenue &amp; Orders Trend
              </h2>
              <span style={{ fontSize: 12, color: "#6b7280" }}>
                {data?.start_date} → {data?.end_date}
              </span>
            </div>
            {daily.length === 0 ? (
              <div style={{ padding: 30, textAlign: "center", color: "#9ca3af", fontSize: 13 }}>
                No sales data in this period.
              </div>
            ) : (
              <div
                style={{
                  display: "flex",
                  alignItems: "flex-end",
                  gap: daily.length > 14 ? 4 : 10,
                  height: 185,
                  paddingTop: 18,
                  borderBottom: "1px solid #e5e7eb",
                }}
              >
                {daily.map((d) => {
                  const pct = Math.max(6, Math.round((Number(d.revenue || 0) / maxRev) * 100));
                  return (
                    <div
                      key={d.date}
                      title={`${d.label}: ${formatMoney(d.revenue)} (${d.orders} orders)`}
                      style={{
                        flex: 1,
                        display: "flex",
                        flexDirection: "column",
                        alignItems: "center",
                        height: "100%",
                        justifyContent: "flex-end",
                      }}
                    >
                      <div
                        style={{
                          width: "100%",
                          maxWidth: 34,
                          height: `${pct}%`,
                          background: `linear-gradient(180deg, ${ACCENT}, #e44fe4)`,
                          borderRadius: "6px 6px 0 0",
                          transition: "height 0.25s ease",
                        }}
                      />
                      {daily.length <= 10 && (
                        <div style={{ fontSize: 10, color: "#6b7280", marginTop: 6, whiteSpace: "nowrap" }}>
                          {d.label}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Orders by Source */}
          <div style={cardStyle}>
            <h2 style={{ margin: "0 0 14px", fontSize: 15, fontWeight: 700, color: "#111827" }}>
              Orders by Channel
            </h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {Object.entries(SOURCE_META).map(([key, meta]) => {
                const cnt = Number(bySource[key] || 0);
                const pct = totalSourceOrders > 0 ? Math.round((cnt / totalSourceOrders) * 100) : 0;
                return (
                  <div key={key}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                      <span style={{ fontWeight: 600, color: "#374151" }}>{meta.label}</span>
                      <span style={{ color: "#6b7280" }}>
                        <strong>{cnt}</strong> ({pct}%)
                      </span>
                    </div>
                    <div style={{ height: 8, background: "#f3f4f6", borderRadius: 999, overflow: "hidden" }}>
                      <div
                        style={{
                          width: `${pct}%`,
                          height: "100%",
                          background: meta.color,
                          borderRadius: 999,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Bottom Row: Top Selling Medicines + Alerts */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
            gap: 16,
          }}
        >
          {/* Top Selling Medicines */}
          <div style={cardStyle}>
            <h2 style={{ margin: "0 0 12px", fontSize: 15, fontWeight: 700, color: "#111827" }}>
              Top Selling Medicines
            </h2>
            {topMeds.length === 0 ? (
              <div style={{ color: "#9ca3af", fontSize: 13, padding: "12px 0" }}>
                No medicine sales recorded in this period.
              </div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left", color: "#6b7280" }}>
                    <th style={{ padding: "6px 0" }}>Medicine</th>
                    <th style={{ padding: "6px 0", textAlign: "center" }}>Qty</th>
                    <th style={{ padding: "6px 0", textAlign: "right" }}>Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {topMeds.map((m, idx) => (
                    <tr key={idx} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "8px 0", fontWeight: 600, color: "#111827" }}>{m.medicine_name}</td>
                      <td style={{ padding: "8px 0", textAlign: "center" }}>{m.quantity_sold}</td>
                      <td style={{ padding: "8px 0", textAlign: "right", fontWeight: 700 }}>
                        {formatMoney(m.revenue)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* Low-Stock Alerts */}
          <div style={cardStyle}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: "#991b1b" }}>
                Low-Stock Alerts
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

          {/* Expiring Soon Alerts */}
          <div style={cardStyle}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: "#9a3412" }}>
                Expiring Within 30 Days
              </h2>
              <Link to={`${basePrefix}/medicines`} style={{ fontSize: 12, color: "#6b7280", textDecoration: "none" }}>
                View Batches →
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

const quickLinkStyle = (bg, color) => ({
  background: bg,
  color,
  textDecoration: "none",
  borderRadius: 9,
  padding: "7px 13px",
  fontSize: 12,
  fontWeight: 700,
});
