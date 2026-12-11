import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { hospitalApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const PERIODS = [
  { key: "7d", label: "7 Days" },
  { key: "30d", label: "30 Days" },
  { key: "90d", label: "90 Days" },
];

const SOURCE_COLORS = {
  walk_in: "#e44fe4",
  phone: "#2563eb",
  whatsapp_ai: "#16a34a",
  web_voice_ai: "#7c3aed",
};

function csvCell(v) {
  return `"${String(v ?? "").replace(/"/g, '""')}"`;
}

export default function HospitalReports({ staff = false }) {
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
      const res = await hospitalApi.getReports(period);
      setReport(res.data || null);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load hospital historical reports.");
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
      ["Hospital Financial & Clinical Analytics Report", `${report.start_date} to ${report.end_date}`],
      [],
      ["Financial Summary", "Value"],
      [`Gross Billed (${currLabel})`, fin.gross_billed ?? 0],
      [`Total Collected (${currLabel})`, fin.total_collected ?? 0],
      [`Pending Dues (${currLabel})`, fin.pending_dues ?? 0],
      ["Collection Rate (%)", fin.collection_rate_pct ?? 0],
      [`Average Bill Value (${currLabel})`, fin.average_bill_value ?? 0],
      ["Total OPD Visits", fin.total_opd_visits ?? 0],
      ["Total IPD Admissions", fin.total_ipd_admissions ?? 0],
      ["Total Lab Orders", fin.total_lab_orders ?? 0],
      [],
      ["Revenue by Category"],
      ["Category", "Volume", `Billed (${currLabel})`, `Collected (${currLabel})`],
      ...(report.revenue_by_category || []).map((c) => [c.category, c.count, c.billed, c.collected]),
      [],
      ["Department Performance"],
      ["Department", "OPD Visits", "Completed", `Billed (${currLabel})`, `Collected (${currLabel})`],
      ...(report.department_performance || []).map((d) => [d.department_name, d.opd_visits, d.completed_visits, d.billed, d.collected]),
      [],
      ["Doctor Performance"],
      ["Doctor", "Department", "Visits", "Completed", `Billed (${currLabel})`, `Collected (${currLabel})`],
      ...(report.doctor_performance || []).map((d) => [d.full_name, d.department_name, d.total_visits, d.completed_visits, d.billed, d.collected]),
      [],
      ["Daily Revenue Trend"],
      ["Date", `Billed (${currLabel})`, `Collected (${currLabel})`, "OPD", "IPD", "Lab"],
      ...(report.daily_trend || []).map((d) => [d.date, d.billed, d.collected, d.opd_count, d.ipd_count, d.lab_count]),
    ];

    const csv = rows.map((r) => r.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `hospital-reports-${period}-${report.end_date}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const fin = report?.financial_summary || {};
  const trend = report?.daily_trend || [];
  const maxTrendVal = Math.max(1, ...trend.map((t) => Number(t.billed || 0)));
  const categories = report?.revenue_by_category || [];
  const maxCatVal = Math.max(1, ...categories.map((c) => Number(c.billed || 0)));
  const sources = report?.booking_sources || [];
  const departments = report?.department_performance || [];
  const doctors = report?.doctor_performance || [];

  const kpiCards = [
    { label: "Gross Billed", value: formatMoney(fin.gross_billed), sub: `${report?.start_date || "—"} to ${report?.end_date || "—"}`, color: "#0f172a" },
    { label: "Total Collected", value: formatMoney(fin.total_collected), sub: `${fin.collection_rate_pct ?? 0}% collection rate`, color: "#047857" },
    { label: "Pending Dues", value: formatMoney(fin.pending_dues), sub: `Avg bill ${formatMoney(fin.average_bill_value)}`, color: "#b45309" },
    { label: "Patient Volume", value: (fin.total_opd_visits || 0) + (fin.total_ipd_admissions || 0), sub: `${fin.total_opd_visits || 0} OPD • ${fin.total_ipd_admissions || 0} IPD • ${fin.total_lab_orders || 0} Lab`, color: "#86198f" },
  ];

  return (
    <Layout
      title="Hospital Financial & Clinical Reports"
      subtitle="Historical revenue trends, OPD/IPD/Lab breakdown, booking channels, and department & doctor performance."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 18 }}>
        {/* Controls Bar */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e2e8f0",
            borderRadius: 14,
            padding: "12px 16px",
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
          }}
        >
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

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={() => window.print()}
              disabled={!report}
              style={{
                border: "1px solid #cbd5e1",
                background: "#fff",
                color: "#0f172a",
                borderRadius: 10,
                padding: "8px 14px",
                fontSize: 12.5,
                fontWeight: 700,
                cursor: report ? "pointer" : "not-allowed",
              }}
            >
              🖨️ Print Report
            </button>
            <button
              type="button"
              onClick={handleExportCsv}
              disabled={!report}
              style={{
                border: "none",
                background: ACCENT,
                color: "#240729",
                borderRadius: 10,
                padding: "8px 16px",
                fontSize: 12.5,
                fontWeight: 800,
                cursor: report ? "pointer" : "not-allowed",
              }}
            >
              ⬇ Export CSV
            </button>
          </div>
        </div>

        {error && (
          <div style={{ background: "#fef2f2", border: "1px solid #fecaca", color: "#991b1b", borderRadius: 12, padding: "10px 14px", fontSize: 13, fontWeight: 600 }}>
            ⚠️ {error}
          </div>
        )}

        {/* Financial KPIs */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          {kpiCards.map((c) => (
            <div
              key={c.label}
              style={{
                background: "#fff",
                border: "1px solid #e2e8f0",
                borderRadius: 15,
                padding: "16px 18px",
                boxShadow: "0 1px 3px rgba(15, 23, 42, 0.04)",
              }}
            >
              <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>{c.label}</div>
              <div style={{ fontSize: 23, fontWeight: 800, color: c.color, marginTop: 6 }}>
                {loading ? "—" : c.value}
              </div>
              <div style={{ fontSize: 11.5, color: "#64748b", marginTop: 4 }}>{c.sub}</div>
            </div>
          ))}
        </div>

        {/* Daily Revenue Trend Chart */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, padding: 18, display: "grid", gap: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 800, color: "#0f172a" }}>📈 Daily Revenue Trend</h3>
              <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>Billed vs collected across OPD, IPD, and Lab</div>
            </div>
            <div style={{ display: "flex", gap: 12, fontSize: 11.5, fontWeight: 700, color: "#475569" }}>
              <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: "#e2e8f0", marginRight: 5 }} />Billed</span>
              <span><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: ACCENT, marginRight: 5 }} />Collected</span>
            </div>
          </div>

          {loading ? (
            <div style={{ padding: 24, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading chart...</div>
          ) : (
            <div style={{ display: "flex", alignItems: "flex-end", gap: trend.length > 35 ? 3 : 6, height: 160, paddingTop: 10, overflowX: "auto" }}>
              {trend.map((d) => {
                const billedPct = Math.max(4, Math.round((Number(d.billed || 0) / maxTrendVal) * 125));
                const colPct = Math.round((Number(d.collected || 0) / maxTrendVal) * 125);
                return (
                  <div
                    key={d.date}
                    title={`${d.date}: Billed ${formatMoney(d.billed)} • Collected ${formatMoney(d.collected)}`}
                    style={{
                      flex: "1 0 12px",
                      minWidth: trend.length > 40 ? 8 : 16,
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      gap: 4,
                    }}
                  >
                    <div style={{ width: "100%", height: 130, display: "flex", alignItems: "flex-end", justifyContent: "center", position: "relative" }}>
                      <div style={{ width: "75%", height: d.billed > 0 ? billedPct : 3, background: "#e2e8f0", borderRadius: "4px 4px 0 0", position: "relative", overflow: "hidden" }}>
                        <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, height: colPct, background: ACCENT }} />
                      </div>
                    </div>
                    {(trend.length <= 15 || trend.indexOf(d) % Math.ceil(trend.length / 8) === 0) && (
                      <span style={{ fontSize: 10, color: "#64748b", whiteSpace: "nowrap" }}>{d.label}</span>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Revenue by Category + Booking Channels */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16 }}>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, padding: 18, display: "grid", gap: 12 }}>
            <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 800, color: "#0f172a" }}>🏥 Revenue by Category</h3>
            {categories.map((cat) => {
              const widthPct = Math.round((Number(cat.billed || 0) / maxCatVal) * 100);
              return (
                <div key={cat.category} style={{ display: "grid", gap: 5 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                    <span style={{ fontWeight: 800, color: "#0f172a" }}>{cat.category} ({cat.count})</span>
                    <span style={{ fontWeight: 700, color: "#047857" }}>
                      {formatMoney(cat.collected)} <span style={{ color: "#64748b", fontWeight: 500 }}>/ {formatMoney(cat.billed)} billed</span>
                    </span>
                  </div>
                  <div style={{ height: 8, background: "#f1f5f9", borderRadius: 999, overflow: "hidden" }}>
                    <div style={{ width: `${Math.min(100, widthPct)}%`, height: "100%", background: ACCENT, borderRadius: 999 }} />
                  </div>
                </div>
              );
            })}
          </div>

          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, padding: 18, display: "grid", gap: 12 }}>
            <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 800, color: "#0f172a" }}>📲 OPD Booking Channels</h3>
            {sources.map((src) => (
              <div key={src.source} style={{ display: "grid", gap: 5 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                  <span style={{ fontWeight: 700, color: "#0f172a" }}>{src.label}</span>
                  <span style={{ fontWeight: 700, color: "#475569" }}>{src.count} bookings ({src.pct}%)</span>
                </div>
                <div style={{ height: 8, background: "#f1f5f9", borderRadius: 999, overflow: "hidden" }}>
                  <div style={{ width: `${Math.min(100, src.pct || 0)}%`, height: "100%", background: SOURCE_COLORS[src.source] || ACCENT, borderRadius: 999 }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Department & Doctor Performance Tables */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))", gap: 16 }}>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
            <div style={{ padding: "14px 18px", borderBottom: "1px solid #e2e8f0", fontWeight: 800, fontSize: 15, color: "#0f172a" }}>
              🏢 Department Performance
            </div>
            {departments.length === 0 ? (
              <div style={{ padding: 20, fontSize: 13, color: "#64748b" }}>No OPD department visits in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "9px 14px" }}>Department</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Visits</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Billed</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Collected</th>
                  </tr>
                </thead>
                <tbody>
                  {departments.map((d) => (
                    <tr key={d.department_name} style={{ borderBottom: "1px solid #f1f5f9" }}>
                      <td style={{ padding: "10px 14px", fontWeight: 700, color: "#0f172a" }}>{d.department_name}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", color: "#475569" }}>{d.opd_visits}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 600 }}>{formatMoney(d.billed)}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 700, color: "#047857" }}>{formatMoney(d.collected)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
            <div style={{ padding: "14px 18px", borderBottom: "1px solid #e2e8f0", fontWeight: 800, fontSize: 15, color: "#0f172a" }}>
              👨‍⚕️ Doctor Performance
            </div>
            {doctors.length === 0 ? (
              <div style={{ padding: 20, fontSize: 13, color: "#64748b" }}>No doctor consultations in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "9px 14px" }}>Doctor</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Visits</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Billed</th>
                    <th style={{ padding: "9px 14px", textAlign: "right" }}>Collected</th>
                  </tr>
                </thead>
                <tbody>
                  {doctors.map((d) => (
                    <tr key={d.doctor_id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                      <td style={{ padding: "10px 14px" }}>
                        <div style={{ fontWeight: 700, color: "#0f172a" }}>{d.full_name}</div>
                        <div style={{ fontSize: 11, color: "#64748b" }}>{d.department_name || d.specialization}</div>
                      </td>
                      <td style={{ padding: "10px 14px", textAlign: "right", color: "#475569" }}>{d.total_visits}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 600 }}>{formatMoney(d.billed)}</td>
                      <td style={{ padding: "10px 14px", textAlign: "right", fontWeight: 700, color: "#047857" }}>{formatMoney(d.collected)}</td>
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
