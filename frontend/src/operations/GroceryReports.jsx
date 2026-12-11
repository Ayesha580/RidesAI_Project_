import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { groceryApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const PERIODS = [
  { key: "7d", label: "7 Days" },
  { key: "30d", label: "30 Days" },
  { key: "90d", label: "90 Days" },
];

const SOURCE_META = [
  { key: "pos", label: "POS Counter", color: "#e44fe4" },
  { key: "whatsapp", label: "WhatsApp AI", color: "#16a34a" },
  { key: "web_agent", label: "Web Voice AI", color: "#7c3aed" },
  { key: "dashboard", label: "Dashboard", color: "#0284c7" },
];

const SLOT_META = [
  { key: "express", label: "Express (45m)" },
  { key: "morning", label: "Morning" },
  { key: "afternoon", label: "Afternoon" },
  { key: "evening", label: "Evening" },
  { key: "walkin", label: "Walk-in / Counter" },
];

const PAY_META = [
  { key: "cash", label: "Cash" },
  { key: "card", label: "Card" },
  { key: "online", label: "Online" },
  { key: "cod", label: "COD" },
  { key: "credit", label: "Credit / Khata" },
];

function csvCell(v) {
  return `"${String(v ?? "").replace(/"/g, '""')}"`;
}

export default function GroceryReports({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [period, setPeriod] = useState("30d");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadReports = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await groceryApi.getReports(period);
      setReport(data || null);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load grocery historical reports.");
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleExportCsv = () => {
    if (!report) return;
    const fin = report.financial_summary || {};
    const rows = [
      ["Grocery Mart Financial & Perishable Analytics", `${report.start_date} to ${report.end_date}`],
      [],
      ["Financial Summary", "Value"],
      [`Gross Revenue (${currLabel})`, fin.gross_revenue ?? 0],
      [`Estimated COGS (${currLabel})`, fin.estimated_cogs ?? 0],
      [`Estimated Gross Profit (${currLabel})`, fin.estimated_gross_profit ?? 0],
      [`Total Collected (${currLabel})`, fin.total_collected ?? 0],
      [`Pending Khata Dues (${currLabel})`, fin.pending_khata_dues ?? 0],
      ["Total Orders", fin.total_orders ?? 0],
      [`Average Basket Value (${currLabel})`, fin.average_basket_value ?? 0],
      [`Expiry Risk Value (${currLabel})`, fin.expiry_risk_value ?? 0],
      [],
      ["Category Performance"],
      ["Category", "Qty Sold", `Revenue (${currLabel})`, `Profit (${currLabel})`],
      ...(report.category_performance || []).map((c) => [c.category_label, c.units_sold, c.revenue, c.profit]),
      [],
      ["Top 10 Selling Items"],
      ["Item", "Unit", "Qty Sold", `Revenue (${currLabel})`, `Profit (${currLabel})`],
      ...(report.top_selling_items || []).map((p) => [p.item_name, p.unit, p.quantity_sold, p.revenue, p.profit]),
      [],
      ["Perishable Expiry Risk (<= 7 days)"],
      ["SKU", "Item", "Expiry Date", "Stock", "Unit", `Value at Risk (${currLabel})`],
      ...(report.expiry_risk_report || []).map((r) => [r.sku, r.name, r.expiry_date, r.stock_qty, r.unit, r.retail_value_at_risk]),
      [],
      ["Daily Trend"],
      ["Date", "Orders", `Revenue (${currLabel})`, `Profit (${currLabel})`],
      ...(report.daily_trend || []).map((d) => [d.date, d.orders, d.revenue, d.profit]),
    ];

    const csv = rows.map((r) => r.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `grocery-reports-${period}-${report.end_date}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const fin = report?.financial_summary || {};
  const trend = report?.daily_trend || [];
  const maxRev = Math.max(1, ...trend.map((d) => Number(d.revenue || 0)));
  const sources = report?.sales_by_source || {};
  const totalSourceRev = Math.max(1, Object.values(sources).reduce((s, x) => s + Number(x?.revenue || 0), 0));
  const slots = report?.delivery_slot_breakdown || {};
  const payMethods = report?.payment_methods || {};
  const categories = report?.category_performance || [];
  const topItems = report?.top_selling_items || [];
  const expiryRisk = report?.expiry_risk_report || [];
  const marginPct = fin.gross_revenue > 0 ? Math.round((fin.estimated_gross_profit / fin.gross_revenue) * 100) : 0;

  const kpiCards = [
    { label: "Gross Revenue", value: formatMoney(fin.gross_revenue), sub: `${fin.total_orders || 0} orders • ${formatMoney(fin.total_collected)} collected`, color: "#0f172a" },
    { label: "Estimated Gross Profit", value: formatMoney(fin.estimated_gross_profit), sub: `${marginPct}% margin • COGS ${formatMoney(fin.estimated_cogs)}`, color: "#047857" },
    { label: "Avg Basket Value", value: formatMoney(fin.average_basket_value), sub: `Pending khata dues: ${formatMoney(fin.pending_khata_dues)}`, color: "#86198f" },
    { label: "Expiry Risk Value", value: formatMoney(fin.expiry_risk_value), sub: `${expiryRisk.length} perishables expiring ≤7 days`, color: expiryRisk.length > 0 ? "#dc2626" : "#047857" },
  ];

  return (
    <Layout
      title="Grocery Historical Reports & Perishable Analytics"
      subtitle="Revenue & margin trends, delivery slot demand, top-selling staples/produce, and perishable expiry valuation."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 18 }}>
        {/* Controls Bar */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "12px 16px", display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {PERIODS.map((p) => {
              const active = period === p.key;
              return (
                <button
                  key={p.key}
                  type="button"
                  onClick={() => setPeriod(p.key)}
                  style={{
                    border: active ? `1.5px solid ${ACCENT}` : "1px solid #e2e8f0",
                    background: active ? "#fdf4ff" : "#fff",
                    color: active ? "#86198f" : "#475569",
                    borderRadius: 10,
                    padding: "7px 16px",
                    fontSize: 13,
                    fontWeight: 700,
                    cursor: "pointer",
                  }}
                >
                  {p.label}
                </button>
              );
            })}
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" onClick={() => window.print()} disabled={!report} style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#0f172a", borderRadius: 10, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: report ? "pointer" : "not-allowed" }}>
              🖨️ Print Report
            </button>
            <button type="button" onClick={handleExportCsv} disabled={!report} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 10, padding: "8px 16px", fontSize: 12.5, fontWeight: 800, cursor: report ? "pointer" : "not-allowed" }}>
              ⬇ Export CSV
            </button>
          </div>
        </div>

        {error && (
          <div style={{ background: "#fef2f2", border: "1px solid #fecaca", color: "#991b1b", borderRadius: 12, padding: "10px 14px", fontSize: 13, fontWeight: 600 }}>
            ⚠️ {error}
          </div>
        )}

        {/* KPI Cards */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          {kpiCards.map((c) => (
            <div key={c.label} style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 15, padding: "16px 18px" }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>{c.label}</div>
              <div style={{ fontSize: 23, fontWeight: 800, color: c.color, marginTop: 6 }}>{loading ? "—" : c.value}</div>
              <div style={{ fontSize: 11.5, color: "#64748b", marginTop: 4 }}>{c.sub}</div>
            </div>
          ))}
        </div>

        {/* Daily Revenue & Profit Chart */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, padding: 18, display: "grid", gap: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 800, color: "#0f172a" }}>📈 Daily Revenue &amp; Profit Trend</h3>
              <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>Revenue vs estimated gross profit across {period}</div>
            </div>
            <div style={{ display: "flex", gap: 12, fontSize: 11.5, fontWeight: 700, color: "#475569" }}>
              <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: ACCENT, marginRight: 5 }} />Revenue</span>
              <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: "#10b981", marginRight: 5 }} />Profit</span>
            </div>
          </div>

          {loading ? (
            <div style={{ padding: 24, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading trend...</div>
          ) : (
            <div style={{ display: "flex", alignItems: "flex-end", gap: trend.length > 35 ? 3 : 6, height: 160, paddingTop: 10, overflowX: "auto" }}>
              {trend.map((d, idx) => {
                const revH = Math.max(4, Math.round((Number(d.revenue || 0) / maxRev) * 125));
                const profH = Math.max(0, Math.round((Math.max(0, Number(d.profit || 0)) / maxRev) * 125));
                return (
                  <div
                    key={d.date}
                    title={`${d.date}: ${d.orders} orders • Rev ${formatMoney(d.revenue)} • Profit ${formatMoney(d.profit)}`}
                    style={{ flex: "1 0 12px", minWidth: trend.length > 40 ? 8 : 16, display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}
                  >
                    <div style={{ width: "100%", height: 130, display: "flex", alignItems: "flex-end", justifyContent: "center" }}>
                      <div style={{ width: "75%", height: d.revenue > 0 ? revH : 3, background: ACCENT, borderRadius: "4px 4px 0 0", position: "relative", overflow: "hidden" }}>
                        <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, height: profH, background: "#10b981" }} />
                      </div>
                    </div>
                    {(trend.length <= 15 || idx % Math.ceil(trend.length / 8) === 0) && (
                      <span style={{ fontSize: 10, color: "#64748b", whiteSpace: "nowrap" }}>{d.label}</span>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Channels + Delivery Slots + Payment Methods */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16 }}>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, padding: 18, display: "grid", gap: 11 }}>
            <h3 style={{ margin: 0, fontSize: 15, fontWeight: 800, color: "#0f172a" }}>📲 Sales Channels</h3>
            {SOURCE_META.map((s) => {
              const row = sources[s.key] || { orders: 0, revenue: 0 };
              const pct = Math.round((Number(row.revenue || 0) / totalSourceRev) * 100);
              return (
                <div key={s.key} style={{ display: "grid", gap: 4 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                    <span style={{ fontWeight: 700 }}>{s.label} ({row.orders})</span>
                    <span style={{ fontWeight: 800, color: "#047857" }}>{formatMoney(row.revenue)}</span>
                  </div>
                  <div style={{ height: 7, background: "#f1f5f9", borderRadius: 999, overflow: "hidden" }}>
                    <div style={{ width: `${Math.min(100, pct)}%`, height: "100%", background: s.color, borderRadius: 999 }} />
                  </div>
                </div>
              );
            })}
          </div>

          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, padding: 18, display: "grid", gap: 10, alignContent: "start" }}>
            <h3 style={{ margin: 0, fontSize: 15, fontWeight: 800, color: "#0f172a" }}>🚚 Delivery Slot Demand</h3>
            {SLOT_META.map((s) => {
              const row = slots[s.key] || { orders: 0, revenue: 0 };
              return (
                <div key={s.key} style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, padding: "6px 10px", background: "#f8fafc", borderRadius: 8 }}>
                  <span style={{ fontWeight: 700 }}>{s.label}</span>
                  <span style={{ fontWeight: 800, color: "#0f172a" }}>{row.orders} orders • {formatMoney(row.revenue)}</span>
                </div>
              );
            })}
          </div>

          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, padding: 18, display: "grid", gap: 10, alignContent: "start" }}>
            <h3 style={{ margin: 0, fontSize: 15, fontWeight: 800, color: "#0f172a" }}>💳 Payment Methods</h3>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              {PAY_META.map((pm) => (
                <div key={pm.key} style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 10, padding: 10 }}>
                  <div style={{ fontSize: 11, color: "#64748b", fontWeight: 700 }}>{pm.label}</div>
                  <div style={{ fontSize: 15, fontWeight: 800, color: "#0f172a", marginTop: 3 }}>{formatMoney(payMethods[pm.key])}</div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Category Performance & Top 10 Selling Items */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))", gap: 16 }}>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
            <div style={{ padding: "14px 18px", borderBottom: "1px solid #e2e8f0", fontWeight: 800, fontSize: 15, color: "#0f172a" }}>
              🏷️ Category Performance
            </div>
            {categories.length === 0 ? (
              <div style={{ padding: 20, fontSize: 13, color: "#64748b" }}>No category sales in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "9px 14px" }}>Category</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Qty Sold</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Revenue</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Profit</th>
                  </tr>
                </thead>
                <tbody>
                  {categories.map((c) => (
                    <tr key={c.category} style={{ borderBottom: "1px solid #f1f5f9" }}>
                      <td style={{ padding: "10px 14px", fontWeight: 700, color: "#0f172a" }}>{c.category_label}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", color: "#475569" }}>{c.units_sold}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 700 }}>{formatMoney(c.revenue)}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 700, color: "#047857" }}>{formatMoney(c.profit)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
            <div style={{ padding: "14px 18px", borderBottom: "1px solid #e2e8f0", fontWeight: 800, fontSize: 15, color: "#0f172a" }}>
              🏆 Top 10 Selling Items
            </div>
            {topItems.length === 0 ? (
              <div style={{ padding: 20, fontSize: 13, color: "#64748b" }}>No item sales in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "9px 14px" }}>Item</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Qty</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Revenue</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Profit</th>
                  </tr>
                </thead>
                <tbody>
                  {topItems.map((it, idx) => (
                    <tr key={`${it.item_name}-${idx}`} style={{ borderBottom: "1px solid #f1f5f9" }}>
                      <td style={{ padding: "10px 14px", fontWeight: 700, color: "#0f172a" }}>{it.item_name}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", color: "#475569" }}>{it.quantity_sold} {it.unit}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 700 }}>{formatMoney(it.revenue)}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 700, color: "#047857" }}>{formatMoney(it.profit)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>

        {/* Perishable Expiry Risk Valuation */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
          <div style={{ padding: "14px 18px", borderBottom: "1px solid #e2e8f0", fontWeight: 800, fontSize: 15, color: "#0f172a" }}>
            ⏳ Perishable Expiry Risk Valuation (Expiring Within 7 Days)
          </div>
          {expiryRisk.length === 0 ? (
            <div style={{ padding: 20, fontSize: 13, color: "#047857", fontWeight: 700 }}>
              No active perishables expiring within the next 7 days.
            </div>
          ) : (
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead>
                <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                  <th style={{ padding: "9px 14px" }}>SKU / Item</th>
                  <th style={{ padding: "9px 14px" }}>Expiry Date</th>
                  <th style={{ padding: "9px 14px", textAlign: "right" }}>Remaining Stock</th>
                  <th style={{ padding: "9px 14px", textAlign: "right" }}>Retail Value at Risk</th>
                </tr>
              </thead>
              <tbody>
                {expiryRisk.map((r) => (
                  <tr key={r.product_id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                    <td style={{ padding: "10px 14px" }}>
                      <div style={{ fontWeight: 700, color: "#0f172a" }}>{r.name}</div>
                      <div style={{ fontSize: 11, color: "#64748b" }}>{r.sku}</div>
                    </td>
                    <td style={{ padding: "10px 14px", fontWeight: 700, color: r.days_until_expiry <= 2 ? "#dc2626" : "#b45309" }}>
                      {r.expiry_date} ({r.days_until_expiry <= 0 ? "Expired" : `${r.days_until_expiry}d left`})
                    </td>
                    <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 700 }}>{r.stock_qty} {r.unit}</td>
                    <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 800, color: "#b91c1c" }}>{formatMoney(r.retail_value_at_risk)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </Layout>
  );
}
