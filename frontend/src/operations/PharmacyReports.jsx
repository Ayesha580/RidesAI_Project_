import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { pharmacyApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const PERIODS = [
  { key: "7d", label: "7 Days" },
  { key: "30d", label: "30 Days" },
  { key: "90d", label: "90 Days" },
];

const SOURCE_COLORS = {
  pos: "#e44fe4",
  whatsapp: "#16a34a",
  web_agent: "#7c3aed",
  dashboard: "#0284c7",
};

function csvCell(v) {
  const s = String(v ?? "").replace(/"/g, '""');
  return `"${s}"`;
}

export default function PharmacyReports({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [period, setPeriod] = useState("30d");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await pharmacyApi.getReports(period);
      setReport(res.data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load pharmacy financial reports.");
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  const fin = report?.financial_summary || {};
  const paidInfo = fin.paid_vs_unpaid || {};
  const byCategory = report?.sales_by_category || [];
  const bySource = report?.sales_by_source || [];
  const topMeds = report?.top_selling_medicines || [];
  const expRisk = report?.expiry_risk_report || [];
  const totalSourceRev = bySource.reduce((acc, s) => acc + Number(s.revenue || 0), 0);

  const handleExportCsv = () => {
    if (!report) return;
    const rows = [
      ["Pharmacy Financial & Inventory Report", `${report.start_date} to ${report.end_date}`],
      [],
      ["FINANCIAL SUMMARY"],
      ["Metric", "Value"],
      [`Gross Revenue (${currLabel})`, fin.gross_revenue ?? 0],
      [`Estimated COGS (${currLabel})`, fin.estimated_cogs ?? 0],
      [`Estimated Profit (${currLabel})`, fin.estimated_profit ?? 0],
      [`Average Order Value (${currLabel})`, fin.average_order_value ?? 0],
      ["Total Orders", fin.total_orders ?? 0],
      [`Paid Revenue (${currLabel})`, paidInfo.paid_revenue ?? 0],
      [`Unpaid / COD Revenue (${currLabel})`, paidInfo.unpaid_revenue ?? 0],
      [`30-Day Expiry Risk Value (${currLabel})`, fin.expiry_risk_value ?? 0],
      [],
      ["SALES BY CATEGORY"],
      ["Category", "Units Sold", `Revenue (${currLabel})`],
      ...byCategory.map((c) => [c.label, c.units_sold, c.revenue]),
      [],
      ["TOP 10 SELLING MEDICINES"],
      ["Medicine", "Category", "Quantity Sold", `Revenue (${currLabel})`],
      ...topMeds.map((m) => [m.medicine_name, m.category, m.quantity_sold, m.revenue]),
      [],
      ["EXPIRY RISK REPORT (NEXT 30 DAYS)"],
      ["Medicine", "SKU", "Batch #", "Expiry Date", "Days Left", "Qty Available", `Retail Value at Risk (${currLabel})`],
      ...expRisk.map((e) => [
        e.medicine_name,
        e.sku,
        e.batch_number,
        e.expiry_date,
        e.days_left,
        e.quantity_available,
        e.value_at_risk,
      ]),
    ];

    const csv = rows.map((r) => r.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `pharmacy-report-${period}-${report.end_date || "export"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Layout title="Pharmacy Reports & Analytics">
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "8px 4px 36px" }}>
        {/* Header + Controls */}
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
              Pharmacy Financial &amp; Inventory Reports
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Profit margins, channel attribution, category performance, and 30-day expiry risk valuation
              {report ? ` (${report.start_date} → ${report.end_date})` : ""}.
            </p>
          </div>
          <div className="no-print" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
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
            <button
              type="button"
              onClick={handleExportCsv}
              disabled={!report}
              style={{
                background: ACCENT,
                color: "#111827",
                border: "none",
                borderRadius: 9,
                padding: "8px 14px",
                fontSize: 12,
                fontWeight: 700,
                cursor: report ? "pointer" : "not-allowed",
              }}
            >
              Export CSV
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              style={{
                background: "#fff",
                color: "#111827",
                border: "1px solid #d1d5db",
                borderRadius: 9,
                padding: "8px 14px",
                fontSize: 12,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Print Report
            </button>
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

        {/* Financial KPI Cards */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))",
            gap: 14,
            marginBottom: 20,
          }}
        >
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Gross Revenue</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#111827" }}>
              {loading ? "—" : formatMoney(fin.gross_revenue)}
            </div>
            <div style={kpiSubStyle}>
              Paid: {formatMoney(paidInfo.paid_revenue)} · Unpaid/COD: {formatMoney(paidInfo.unpaid_revenue)}
            </div>
          </div>
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Estimated Profit</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#047857" }}>
              {loading ? "—" : formatMoney(fin.estimated_profit)}
            </div>
            <div style={kpiSubStyle}>Est. COGS: {formatMoney(fin.estimated_cogs)}</div>
          </div>
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Average Order Value</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#7c3aed" }}>
              {loading ? "—" : formatMoney(fin.average_order_value)}
            </div>
            <div style={kpiSubStyle}>Across {fin.total_orders ?? 0} valid orders</div>
          </div>
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Expiry Risk Value (30d)</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#dc2626" }}>
              {loading ? "—" : formatMoney(fin.expiry_risk_value)}
            </div>
            <div style={kpiSubStyle}>{expRisk.length} batch(es) expiring within 30 days</div>
          </div>
        </div>

        {/* Channel Breakdown + Category Performance */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))",
            gap: 16,
            marginBottom: 20,
          }}
        >
          {/* Channel Breakdown */}
          <div style={cardStyle}>
            <h2 style={sectionTitleStyle}>Channel Breakdown (POS vs WhatsApp vs Web AI)</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 13 }}>
              {bySource.map((s) => {
                const pct = totalSourceRev > 0 ? Math.round((Number(s.revenue || 0) / totalSourceRev) * 100) : 0;
                return (
                  <div key={s.source}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                      <span style={{ fontWeight: 600, color: "#111827" }}>{s.label}</span>
                      <span style={{ color: "#4b5563" }}>
                        <strong>{formatMoney(s.revenue)}</strong> · {s.orders} order(s) ({pct}%)
                      </span>
                    </div>
                    <div style={{ height: 8, background: "#f3f4f6", borderRadius: 999, overflow: "hidden" }}>
                      <div
                        style={{
                          width: `${pct}%`,
                          height: "100%",
                          background: SOURCE_COLORS[s.source] || ACCENT,
                          borderRadius: 999,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Category Performance */}
          <div style={cardStyle}>
            <h2 style={sectionTitleStyle}>Category Performance</h2>
            {byCategory.length === 0 ? (
              <div style={{ color: "#9ca3af", fontSize: 13 }}>No category sales in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left", color: "#6b7280" }}>
                    <th style={{ padding: "6px 0" }}>Category</th>
                    <th style={{ padding: "6px 0", textAlign: "center" }}>Units Sold</th>
                    <th style={{ padding: "6px 0", textAlign: "right" }}>Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {byCategory.map((c) => (
                    <tr key={c.category} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "8px 0", fontWeight: 600, color: "#111827" }}>{c.label}</td>
                      <td style={{ padding: "8px 0", textAlign: "center" }}>{c.units_sold}</td>
                      <td style={{ padding: "8px 0", textAlign: "right", fontWeight: 700 }}>
                        {formatMoney(c.revenue)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>

        {/* Top 10 Medicines + Expiring Batches Valuation */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))",
            gap: 16,
          }}
        >
          {/* Top 10 Medicines */}
          <div style={cardStyle}>
            <h2 style={sectionTitleStyle}>Top 10 Selling Medicines</h2>
            {topMeds.length === 0 ? (
              <div style={{ color: "#9ca3af", fontSize: 13 }}>No medicine sales in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left", color: "#6b7280" }}>
                    <th style={{ padding: "6px 0" }}>#</th>
                    <th style={{ padding: "6px 0" }}>Medicine</th>
                    <th style={{ padding: "6px 0" }}>Category</th>
                    <th style={{ padding: "6px 0", textAlign: "center" }}>Qty</th>
                    <th style={{ padding: "6px 0", textAlign: "right" }}>Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {topMeds.map((m, idx) => (
                    <tr key={idx} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "8px 0", color: "#9ca3af", fontWeight: 700 }}>{idx + 1}</td>
                      <td style={{ padding: "8px 0", fontWeight: 600, color: "#111827" }}>{m.medicine_name}</td>
                      <td style={{ padding: "8px 0", color: "#6b7280" }}>{m.category}</td>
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

          {/* Expiring Batches Valuation */}
          <div style={cardStyle}>
            <h2 style={{ ...sectionTitleStyle, color: "#9a3412" }}>
              Expiring Batches Valuation (Next 30 Days)
            </h2>
            {expRisk.length === 0 ? (
              <div style={{ color: "#047857", fontSize: 13 }}>
                No stock at expiry risk within the next 30 days.
              </div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left", color: "#6b7280" }}>
                    <th style={{ padding: "6px 0" }}>Medicine / Batch</th>
                    <th style={{ padding: "6px 0" }}>Expiry</th>
                    <th style={{ padding: "6px 0", textAlign: "center" }}>Qty</th>
                    <th style={{ padding: "6px 0", textAlign: "right" }}>Value at Risk</th>
                  </tr>
                </thead>
                <tbody>
                  {expRisk.map((e) => (
                    <tr key={e.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "8px 0" }}>
                        <div style={{ fontWeight: 600, color: "#111827" }}>{e.medicine_name}</div>
                        <div style={{ fontSize: 11, color: "#6b7280" }}>Batch {e.batch_number}</div>
                      </td>
                      <td style={{ padding: "8px 0", color: "#ea580c", fontWeight: 600 }}>
                        {e.expiry_date} ({e.days_left}d)
                      </td>
                      <td style={{ padding: "8px 0", textAlign: "center" }}>{e.quantity_available}</td>
                      <td style={{ padding: "8px 0", textAlign: "right", fontWeight: 700, color: "#dc2626" }}>
                        {formatMoney(e.value_at_risk)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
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

const kpiLabelStyle = {
  fontSize: 12,
  fontWeight: 600,
  color: "#6b7280",
  marginBottom: 6,
};

const kpiSubStyle = {
  fontSize: 11,
  color: "#6b7280",
  marginTop: 5,
};

const sectionTitleStyle = {
  margin: "0 0 14px",
  fontSize: 15,
  fontWeight: 700,
  color: "#111827",
};
