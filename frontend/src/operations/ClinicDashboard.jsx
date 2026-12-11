import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { clinicApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const LEDGER_FILTERS = [
  { key: "all", label: "All Entries" },
  { key: "due", label: "Unpaid / Due" },
  { key: "queue", label: "In Queue" },
  { key: "completed", label: "Completed" },
];

const VISIT_STATUS_BADGE = {
  scheduled: { bg: "#e0f2fe", color: "#075985", label: "Scheduled" },
  checked_in: { bg: "#fef3c7", color: "#92400e", label: "Waiting" },
  in_consultation: { bg: "#ede9fe", color: "#5b21b6", label: "In Room" },
  completed: { bg: "#dcfce7", color: "#166534", label: "Completed" },
  billed: { bg: "#f3e8ff", color: "#6b21a8", label: "Direct Bill" },
  cancelled: { bg: "#f3f4f6", color: "#4b5563", label: "Cancelled" },
  no_show: { bg: "#fee2e2", color: "#991b1b", label: "No Show" },
};

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

export function formatGreetingName(user) {
  const raw = String(user?.first_name || user?.full_name || "").trim();
  if (!raw) return "there";
  const parts = raw.split(/\s+/).filter(Boolean);
  const honorifics = new Set(["dr.", "dr", "prof.", "prof", "mr.", "mr", "mrs.", "mrs", "ms.", "ms"]);
  if (honorifics.has(parts[0].toLowerCase())) {
    if (parts.length > 1) return `${parts[0]} ${parts[1]}`;
    const last = String(user?.last_name || "").trim().split(/\s+/)[0];
    return last ? `${parts[0]} ${last}` : parts[0];
  }
  return parts[0];
}

export default function ClinicDashboard({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const navigate = useNavigate();
  const basePrefix = staff ? "/staff/m" : "/owner/m";

  const [selectedDate, setSelectedDate] = useState(todayIso());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [ledgerFilter, setLedgerFilter] = useState("all");
  const [busyKey, setBusyKey] = useState(null);

  const loadLedger = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await clinicApi.getDashboardLedger(selectedDate);
      setData(res.data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load today's clinic register.");
    } finally {
      setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    loadLedger();
  }, [loadLedger]);

  const handleMarkPaid = async (row) => {
    setBusyKey(row.row_key);
    setError("");
    try {
      if (row.invoice_id) {
        await clinicApi.patchInvoice(row.invoice_id, { payment_status: "paid" });
      } else if (row.appointment_id) {
        await clinicApi.patchAppointment(row.appointment_id, { payment_status: "paid" });
      }
      await loadLedger();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not update payment status.");
    } finally {
      setBusyKey(null);
    }
  };

  const summary = data?.today_summary || {};
  const methods = summary.collection_by_method || {};
  const doctorFloor = data?.doctor_floor || [];
  const allRows = useMemo(() => data?.daily_ledger || [], [data]);
  const totals = data?.ledger_totals || { total_billed: 0, total_collected: 0, total_balance_due: 0 };

  const filteredRows = useMemo(() => {
    if (ledgerFilter === "due") {
      return allRows.filter((r) => Number(r.balance_due || 0) > 0 || r.payment_status === "unpaid" || r.payment_status === "partial");
    }
    if (ledgerFilter === "queue") {
      return allRows.filter((r) => ["scheduled", "checked_in", "in_consultation"].includes(r.visit_status));
    }
    if (ledgerFilter === "completed") {
      return allRows.filter((r) => r.visit_status === "completed");
    }
    return allRows;
  }, [allRows, ledgerFilter]);

  const greetingName = formatGreetingName(user);

  return (
    <Layout title="Clinic Daily Ledger">
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "6px 4px 36px" }}>
        {/* Header + Date Switcher + Quick Actions */}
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
            <div style={{ fontSize: 11, fontWeight: 700, color: "#9333ea", letterSpacing: 0.6, textTransform: "uppercase" }}>
              Daily Clinic Overview &amp; Cash Register
            </div>
            <h1 style={{ margin: "2px 0 0", fontSize: 22, fontWeight: 800, color: "#111827" }}>
              Welcome back, {greetingName}
            </h1>
          </div>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <input
              type="date"
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value || todayIso())}
              style={{
                padding: "8px 11px",
                borderRadius: 9,
                border: "1px solid #d1d5db",
                fontSize: 12,
                background: "#fff",
              }}
            />
            <button
              type="button"
              onClick={loadLedger}
              style={{
                background: "#fff",
                color: "#111827",
                border: "1px solid #d1d5db",
                borderRadius: 9,
                padding: "8px 12px",
                fontSize: 12,
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Refresh
            </button>
            <Link to={`${basePrefix}/appointments`} style={quickActionStyle(ACCENT, "#111827")}>
              + Book Appointment
            </Link>
            <Link to={`${basePrefix}/billing`} style={quickActionStyle("#ecfdf5", "#047857")}>
              + Create Bill
            </Link>
            <Link to={`${basePrefix}/prescriptions`} style={quickActionStyle("#ede9fe", "#5b21b6")}>
              Write Rx
            </Link>
            <Link to={`${basePrefix}/reports`} style={quickActionStyle("#f3f4f6", "#111827")}>
              Open Reports →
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
              marginBottom: 14,
              fontSize: 13,
            }}
          >
            {error}
          </div>
        )}

        {/* Daily Pulse Strip (5 Clean Cards) */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
            gap: 14,
            marginBottom: 20,
          }}
        >
          {/* Card 1: Today's Patients */}
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Today&apos;s Patients</div>
            <div style={{ fontSize: 25, fontWeight: 800, color: "#111827" }}>
              {loading ? "—" : summary.total_appointments ?? 0}
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6, fontSize: 11 }}>
              <span style={pillStyle("#fef3c7", "#92400e")}>Waiting: {summary.waiting_count ?? 0}</span>
              <span style={pillStyle("#ede9fe", "#5b21b6")}>In Room: {summary.in_consultation_count ?? 0}</span>
              <span style={pillStyle("#dcfce7", "#166534")}>Done: {summary.completed_count ?? 0}</span>
            </div>
          </div>

          {/* Card 2: Cash Collected Today */}
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Collected Today</div>
            <div style={{ fontSize: 25, fontWeight: 800, color: "#047857" }}>
              {loading ? "—" : formatMoney(summary.total_collected_today)}
            </div>
            <div style={{ fontSize: 11, color: "#6b7280", marginTop: 6 }}>
              Cash: {formatMoney(methods.cash)} · Card: {formatMoney(methods.card)} · Online: {formatMoney(methods.online)}
            </div>
          </div>

          {/* Card 3: Pending Dues Today */}
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Pending Dues Today</div>
            <div
              style={{
                fontSize: 25,
                fontWeight: 800,
                color: Number(summary.total_pending_today || 0) > 0 ? "#dc2626" : "#047857",
              }}
            >
              {loading ? "—" : formatMoney(summary.total_pending_today)}
            </div>
            <div style={{ fontSize: 11, color: "#6b7280", marginTop: 6 }}>
              {Number(summary.total_pending_today || 0) > 0
                ? `Out of ${formatMoney(summary.total_billed_today)} billed today`
                : "All today's bills settled"}
            </div>
          </div>

          {/* Card 4: Prescriptions Written */}
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Prescriptions Written</div>
            <div style={{ fontSize: 25, fontWeight: 800, color: "#7c3aed" }}>
              {loading ? "—" : summary.prescriptions_written_today ?? 0}
            </div>
            <div style={{ fontSize: 11, color: "#6b7280", marginTop: 6 }}>
              New patients registered: {summary.new_patients_today ?? 0}
            </div>
          </div>

          {/* Card 5: Doctors On Duty */}
          <div style={cardStyle}>
            <div style={kpiLabelStyle}>Doctors On Duty</div>
            <div style={{ fontSize: 25, fontWeight: 800, color: "#111827" }}>
              {loading ? "—" : summary.active_doctors_count ?? 0}
            </div>
            <div style={{ fontSize: 11, color: "#6b7280", marginTop: 6 }}>
              Active outpatient consultation rooms
            </div>
          </div>
        </div>

        {/* Live Doctor Floor Strip */}
        <div style={{ marginBottom: 20 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <h2 style={{ margin: 0, fontSize: 15, fontWeight: 700, color: "#111827" }}>
              Live Doctor Floor
            </h2>
            <Link to={`${basePrefix}/appointments`} style={{ fontSize: 12, color: "#6b7280", textDecoration: "none", fontWeight: 600 }}>
              Manage Token Queue →
            </Link>
          </div>
          {doctorFloor.length === 0 ? (
            <div style={{ ...cardStyle, color: "#6b7280", fontSize: 13 }}>No active doctors scheduled.</div>
          ) : (
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fill, minmax(235px, 1fr))",
                gap: 12,
              }}
            >
              {doctorFloor.map((df) => (
                <div key={df.doctor_id} style={{ ...cardStyle, padding: 14 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 14, color: "#111827" }}>{df.doctor_name}</div>
                      <div style={{ fontSize: 11, color: "#6b7280" }}>
                        {df.specialization} {df.room_number ? `· ${df.room_number}` : ""}
                      </div>
                    </div>
                    <span
                      style={{
                        background: df.now_serving_token ? "rgba(255,119,255,0.22)" : "#f3f4f6",
                        color: df.now_serving_token ? "#5b21b6" : "#6b7280",
                        padding: "3px 8px",
                        borderRadius: 999,
                        fontSize: 11,
                        fontWeight: 700,
                      }}
                    >
                      {df.now_serving_token ? `Serving #${df.now_serving_token}` : "Room Free"}
                    </span>
                  </div>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      marginTop: 10,
                      paddingTop: 8,
                      borderTop: "1px solid #f3f4f6",
                      fontSize: 12,
                      color: "#4b5563",
                    }}
                  >
                    <span>Waiting: <strong>{df.waiting_count}</strong></span>
                    <span>Done: <strong>{df.completed_count}</strong></span>
                    <span style={{ color: "#047857", fontWeight: 700 }}>{formatMoney(df.today_revenue)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Today's Clinic Ledger (Daily Register / Khata Table) */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e5e7eb",
            borderRadius: 14,
            overflow: "hidden",
            boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
          }}
        >
          <div
            style={{
              padding: "14px 16px",
              borderBottom: "1px solid #e5e7eb",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 10,
            }}
          >
            <div>
              <h2 style={{ margin: 0, fontSize: 16, fontWeight: 700, color: "#111827" }}>
                Today&apos;s Clinic Register (Daily Ledger)
              </h2>
              <div style={{ fontSize: 12, color: "#6b7280" }}>
                Every patient visit, consultation, procedure, and payment for {selectedDate}
              </div>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {LEDGER_FILTERS.map((f) => {
                const active = ledgerFilter === f.key;
                return (
                  <button
                    key={f.key}
                    type="button"
                    onClick={() => setLedgerFilter(f.key)}
                    style={{
                      padding: "6px 13px",
                      borderRadius: 999,
                      border: active ? `1px solid ${ACCENT}` : "1px solid #e5e7eb",
                      background: active ? "rgba(255,119,255,0.18)" : "#fff",
                      fontWeight: active ? 700 : 500,
                      fontSize: 12,
                      cursor: "pointer",
                    }}
                  >
                    {f.label}
                  </button>
                );
              })}
            </div>
          </div>

          {loading ? (
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>
              Loading today&apos;s ledger...
            </div>
          ) : filteredRows.length === 0 ? (
            <div style={{ padding: 42, textAlign: "center", color: "#6b7280" }}>
              No clinic register entries for this filter on {selectedDate}.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Time &amp; Token</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Patient</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Doctor &amp; Visit</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Status</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563", textAlign: "right" }}>Billed</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563", textAlign: "right" }}>Collected</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563", textAlign: "right" }}>Balance Due</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Method</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563", textAlign: "right" }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredRows.map((row) => {
                    const stBadge = VISIT_STATUS_BADGE[row.visit_status] || {
                      bg: "#f3f4f6",
                      color: "#374151",
                      label: row.visit_status_label || row.visit_status,
                    };
                    const hasDue = Number(row.balance_due || 0) > 0;
                    const isBusy = busyKey === row.row_key;
                    return (
                      <tr key={row.row_key} style={{ borderBottom: "1px solid #f3f4f6" }}>
                        <td style={{ padding: "11px 14px" }}>
                          <div style={{ fontWeight: 700, color: "#111827" }}>{row.time}</div>
                          <div style={{ fontSize: 11, color: "#6b7280" }}>
                            {row.token_number ? `Token #${row.token_number}` : "Walk-in Bill"}
                          </div>
                        </td>
                        <td style={{ padding: "11px 14px" }}>
                          <div style={{ fontWeight: 700, color: "#111827" }}>{row.patient_name}</div>
                          {row.patient_code && (
                            <span
                              style={{
                                display: "inline-block",
                                marginTop: 2,
                                fontSize: 10,
                                fontWeight: 700,
                                color: "#5b21b6",
                                background: "rgba(255,119,255,0.16)",
                                padding: "1px 6px",
                                borderRadius: 5,
                              }}
                            >
                              {row.patient_code}
                            </span>
                          )}
                        </td>
                        <td style={{ padding: "11px 14px" }}>
                          <div style={{ fontWeight: 600, color: "#111827" }}>{row.doctor_name || "Clinic Counter"}</div>
                          <div style={{ fontSize: 12, color: "#6b7280" }}>{row.service_or_visit}</div>
                        </td>
                        <td style={{ padding: "11px 14px" }}>
                          <span style={pillStyle(stBadge.bg, stBadge.color)}>{stBadge.label}</span>
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 600 }}>
                          {formatMoney(row.billed_amount)}
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 700, color: "#047857" }}>
                          {formatMoney(row.amount_paid)}
                        </td>
                        <td
                          style={{
                            padding: "11px 14px",
                            textAlign: "right",
                            fontWeight: 700,
                            color: hasDue ? "#dc2626" : "#6b7280",
                          }}
                        >
                          {formatMoney(row.balance_due)}
                        </td>
                        <td style={{ padding: "11px 14px", textTransform: "capitalize", color: "#4b5563" }}>
                          {row.payment_method || "cash"}
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right" }}>
                          <div style={{ display: "inline-flex", gap: 6 }}>
                            {hasDue && (row.invoice_id || row.appointment_id) && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleMarkPaid(row)}
                                style={{
                                  background: "#dcfce7",
                                  color: "#166534",
                                  border: "none",
                                  borderRadius: 7,
                                  padding: "5px 9px",
                                  fontSize: 11,
                                  fontWeight: 700,
                                  cursor: "pointer",
                                }}
                              >
                                Mark Paid
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() =>
                                navigate(
                                  row.invoice_id
                                    ? `${basePrefix}/billing`
                                    : row.appointment_id
                                    ? `${basePrefix}/appointments`
                                    : `${basePrefix}/patients`
                                )
                              }
                              style={{
                                background: "#f3f4f6",
                                color: "#111827",
                                border: "none",
                                borderRadius: 7,
                                padding: "5px 9px",
                                fontSize: 11,
                                fontWeight: 600,
                                cursor: "pointer",
                              }}
                            >
                              View
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot>
                  <tr
                    style={{
                      background: "#faf5ff",
                      borderTop: "2px solid #e5e7eb",
                      fontWeight: 800,
                      fontSize: 13,
                    }}
                  >
                    <td colSpan={4} style={{ padding: "12px 14px", color: "#111827" }}>
                      Daily Register Totals ({allRows.length} entries)
                    </td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#111827" }}>
                      {formatMoney(totals.total_billed)}
                    </td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#047857" }}>
                      {formatMoney(totals.total_collected)}
                    </td>
                    <td
                      style={{
                        padding: "12px 14px",
                        textAlign: "right",
                        color: Number(totals.total_balance_due || 0) > 0 ? "#dc2626" : "#047857",
                      }}
                    >
                      {formatMoney(totals.total_balance_due)}
                    </td>
                    <td colSpan={2} />
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
        </div>
      </div>
    </Layout>
  );
}

const cardStyle = {
  background: "#fff",
  border: "1px solid #e5e7eb",
  borderRadius: 14,
  padding: 16,
  boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
};

const kpiLabelStyle = {
  fontSize: 12,
  fontWeight: 600,
  color: "#6b7280",
  marginBottom: 5,
};

const pillStyle = (bg, color) => ({
  display: "inline-block",
  background: bg,
  color,
  padding: "2px 8px",
  borderRadius: 999,
  fontSize: 11,
  fontWeight: 700,
});

const quickActionStyle = (bg, color) => ({
  background: bg,
  color,
  textDecoration: "none",
  borderRadius: 9,
  padding: "8px 13px",
  fontSize: 12,
  fontWeight: 700,
});
