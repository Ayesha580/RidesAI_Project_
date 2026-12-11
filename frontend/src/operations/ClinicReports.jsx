import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { clinicApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const PERIODS = [
  { key: "7d", label: "7 Days" },
  { key: "30d", label: "30 Days" },
  { key: "90d", label: "90 Days" },
];

const SOURCE_LABELS = {
  reception: { label: "Reception Desk", color: "#e44fe4" },
  whatsapp: { label: "WhatsApp AI", color: "#16a34a" },
  web_agent: { label: "Web Voice AI", color: "#7c3aed" },
  dashboard: { label: "Dashboard", color: "#0284c7" },
};

function csvCell(v) {
  return `"${String(v ?? "").replace(/"/g, '""')}"`;
}

export default function ClinicReports({ staff = false }) {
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
      const res = await clinicApi.getReports(period);
      setReport(res.data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load clinic historical reports.");
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const fin = report?.financial_summary || {};
  const trend = report?.daily_trend || [];
  const docPerf = report?.doctor_performance || [];
  const srvBreak = report?.service_breakdown || [];
  const payMethods = report?.payment_methods || {};
  const sources = report?.booking_sources || {};

  const maxBilled = Math.max(100, ...trend.map((d) => Number(d.billed || 0)));
  const totalSourceCount = Object.values(sources).reduce((a, b) => a + Number(b || 0), 0);

  const handleExportCsv = () => {
    if (!report) return;
    const rows = [
      ["Clinic Financial & Performance Report", `${report.start_date} to ${report.end_date}`],
      [],
      ["FINANCIAL SUMMARY"],
      ["Metric", "Value"],
      [`Gross Billed (${currLabel})`, fin.gross_billed ?? 0],
      [`Total Collected (${currLabel})`, fin.total_collected ?? 0],
      [`Pending Dues (${currLabel})`, fin.pending_dues ?? 0],
      ["Collection Rate (%)", fin.collection_rate_pct ?? 0],
      ["Total Visits", fin.total_visits ?? 0],
      ["Completed Visits", fin.completed_visits ?? 0],
      [`Average Bill Value (${currLabel})`, fin.average_bill_value ?? 0],
      ["Total Prescriptions", fin.total_prescriptions ?? 0],
      [],
      ["DOCTOR PERFORMANCE"],
      ["Doctor", "Specialization", "Visits", "Completed", `Billed (${currLabel})`, `Collected (${currLabel})`],
      ...docPerf.map((d) => [d.doctor_name, d.specialization, d.visits, d.completed, d.billed, d.collected]),
      [],
      ["SERVICES & PROCEDURES"],
      ["Service", "Category", "Count", `Revenue (${currLabel})`],
      ...srvBreak.map((s) => [s.service_name, s.category, s.count, s.revenue]),
      [],
      ["DAILY TREND"],
      ["Date", "Visits", `Billed (${currLabel})`, `Collected (${currLabel})`],
      ...trend.map((t) => [t.date, t.visits, t.billed, t.collected]),
    ];

    const csv = rows.map((r) => r.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `clinic-report-${period}-${report.end_date || "export"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Layout title="Clinic Historical Reports">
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
              Clinic Historical Analytics &amp; Reports
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Long-term collection rates, doctor revenue performance, and service breakdown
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
              marginBottom: 14,
              fontSize: 13,
            }}
          >
            {error}
          </div>
        )}

        {/* Financial KPI Strip */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
            gap: 14,
            marginBottom: 20,
          }}
        >
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Gross Billed</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#111827" }}>
              {loading ? "—" : formatMoney(fin.gross_billed)}
            </div>
            <div style={kpiSubStyle}>
              {fin.total_visits ?? 0} visits ({fin.completed_visits ?? 0} completed)
            </div>
          </div>
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Total Collected</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#047857" }}>
              {loading ? "—" : formatMoney(fin.total_collected)}
            </div>
            <div style={kpiSubStyle}>
              Cash: {formatMoney(payMethods.cash)} · Card: {formatMoney(payMethods.card)} · Online: {formatMoney(payMethods.online)}
            </div>
          </div>
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Pending Dues</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#dc2626" }}>
              {loading ? "—" : formatMoney(fin.pending_dues)}
            </div>
            <div style={kpiSubStyle}>Avg Bill: {formatMoney(fin.average_bill_value)}</div>
          </div>
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Collection Rate</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#7c3aed" }}>
              {loading ? "—" : `${fin.collection_rate_pct ?? 0}%`}
            </div>
            <div style={kpiSubStyle}>{fin.total_prescriptions ?? 0} prescriptions issued</div>
          </div>
        </div>

        {/* Trend + Channels */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))",
            gap: 16,
            marginBottom: 20,
          }}
        >
          {/* Daily Trend Chart */}
          <div style={cardStyle}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <h2 style={sectionTitleStyle}>Daily Visits &amp; Billing Trend</h2>
              <span style={{ fontSize: 12, color: "#6b7280" }}>
                {report?.start_date} → {report?.end_date}
              </span>
            </div>
            {trend.length === 0 ? (
              <div style={{ padding: 30, textAlign: "center", color: "#9ca3af", fontSize: 13 }}>
                No trend data available.
              </div>
            ) : (
              <div
                style={{
                  display: "flex",
                  alignItems: "flex-end",
                  gap: trend.length > 15 ? 3 : 8,
                  height: 180,
                  paddingTop: 16,
                  borderBottom: "1px solid #e5e7eb",
                }}
              >
                {trend.map((d) => {
                  const pct = Math.max(5, Math.round((Number(d.billed || 0) / maxBilled) * 100));
                  return (
                    <div
                      key={d.date}
                      title={`${d.label}: ${d.visits} visits · Billed ${formatMoney(d.billed)} · Collected ${formatMoney(d.collected)}`}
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
                          maxWidth: 30,
                          height: `${pct}%`,
                          background: `linear-gradient(180deg, ${ACCENT}, #e44fe4)`,
                          borderRadius: "5px 5px 0 0",
                        }}
                      />
                      {trend.length <= 10 && (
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

          {/* Booking Channels Breakdown */}
          <div style={cardStyle}>
            <h2 style={sectionTitleStyle}>Appointment Booking Channels</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {Object.entries(SOURCE_LABELS).map(([k, meta]) => {
                const cnt = Number(sources[k] || 0);
                const pct = totalSourceCount > 0 ? Math.round((cnt / totalSourceCount) * 100) : 0;
                return (
                  <div key={k}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
                      <span style={{ fontWeight: 600, color: "#111827" }}>{meta.label}</span>
                      <span style={{ color: "#4b5563" }}>
                        <strong>{cnt}</strong> visits ({pct}%)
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

        {/* Doctor Performance + Top Services Tables */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))",
            gap: 16,
          }}
        >
          {/* Doctor Performance */}
          <div style={cardStyle}>
            <h2 style={sectionTitleStyle}>Doctor Performance</h2>
            {docPerf.length === 0 ? (
              <div style={{ color: "#9ca3af", fontSize: 13 }}>No doctor visits in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left", color: "#6b7280" }}>
                    <th style={{ padding: "6px 0" }}>Doctor</th>
                    <th style={{ padding: "6px 0", textAlign: "center" }}>Visits</th>
                    <th style={{ padding: "6px 0", textAlign: "center" }}>Done</th>
                    <th style={{ padding: "6px 0", textAlign: "right" }}>Billed</th>
                    <th style={{ padding: "6px 0", textAlign: "right" }}>Collected</th>
                  </tr>
                </thead>
                <tbody>
                  {docPerf.map((d) => (
                    <tr key={d.doctor_id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "8px 0" }}>
                        <div style={{ fontWeight: 700, color: "#111827" }}>{d.doctor_name}</div>
                        <div style={{ fontSize: 11, color: "#6b7280" }}>{d.specialization}</div>
                      </td>
                      <td style={{ padding: "8px 0", textAlign: "center" }}>{d.visits}</td>
                      <td style={{ padding: "8px 0", textAlign: "center" }}>{d.completed}</td>
                      <td style={{ padding: "8px 0", textAlign: "right", fontWeight: 600 }}>{formatMoney(d.billed)}</td>
                      <td style={{ padding: "8px 0", textAlign: "right", fontWeight: 700, color: "#047857" }}>
                        {formatMoney(d.collected)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* Top Services & Procedures */}
          <div style={cardStyle}>
            <h2 style={sectionTitleStyle}>Top Services &amp; Procedures</h2>
            {srvBreak.length === 0 ? (
              <div style={{ color: "#9ca3af", fontSize: 13 }}>No service revenue in this period.</div>
            ) : (
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left", color: "#6b7280" }}>
                    <th style={{ padding: "6px 0" }}>Service</th>
                    <th style={{ padding: "6px 0" }}>Category</th>
                    <th style={{ padding: "6px 0", textAlign: "center" }}>Count</th>
                    <th style={{ padding: "6px 0", textAlign: "right" }}>Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {srvBreak.map((s, idx) => (
                    <tr key={idx} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "8px 0", fontWeight: 600, color: "#111827" }}>{s.service_name}</td>
                      <td style={{ padding: "8px 0", color: "#6b7280" }}>{s.category}</td>
                      <td style={{ padding: "8px 0", textAlign: "center" }}>{s.count}</td>
                      <td style={{ padding: "8px 0", textAlign: "right", fontWeight: 700 }}>{formatMoney(s.revenue)}</td>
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
  marginBottom: 5,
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
