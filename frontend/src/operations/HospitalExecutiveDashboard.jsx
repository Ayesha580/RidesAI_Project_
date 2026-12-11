import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { hospitalApi } from "../api/operationsApi";
import { formatGreetingName } from "./ClinicDashboard";

const ACCENT = "#ff77ff";

const LEDGER_FILTERS = [
  { key: "all", label: "All" },
  { key: "OPD", label: "OPD" },
  { key: "IPD", label: "IPD" },
  { key: "Lab", label: "Lab" },
  { key: "due", label: "Unpaid / Due" },
];

const CATEGORY_BADGES = {
  OPD: { bg: "#fdf4ff", color: "#86198f", border: "#f0abfc" },
  IPD: { bg: "#eff6ff", color: "#1d4ed8", border: "#bfdbfe" },
  Lab: { bg: "#ecfeff", color: "#0e7490", border: "#a5f3fc" },
};

const ROW_STATUS_BADGES = {
  booked: { bg: "#eff6ff", color: "#1d4ed8", label: "Booked" },
  checked_in: { bg: "#fefce8", color: "#a16207", label: "Waiting" },
  in_consultation: { bg: "#fdf4ff", color: "#86198f", label: "In Room" },
  completed: { bg: "#ecfdf5", color: "#047857", label: "Completed" },
  cancelled: { bg: "#fef2f2", color: "#b91c1c", label: "Cancelled" },
  no_show: { bg: "#f1f5f9", color: "#475569", label: "No Show" },
  ordered: { bg: "#fefce8", color: "#a16207", label: "Ordered" },
  sample_collected: { bg: "#eff6ff", color: "#1d4ed8", label: "Sample Taken" },
  in_progress: { bg: "#fdf4ff", color: "#86198f", label: "In Lab" },
  admitted: { bg: "#eff6ff", color: "#1d4ed8", label: "Admitted" },
  discharged: { bg: "#ecfdf5", color: "#047857", label: "Discharged" },
};

const DOC_STATUS_BADGE = {
  available: { bg: "#ecfdf5", color: "#047857", label: "Available" },
  in_consultation: { bg: "#fdf4ff", color: "#86198f", label: "In Consult" },
  in_surgery: { bg: "#fef2f2", color: "#b91c1c", label: "In Surgery" },
  on_round: { bg: "#fefce8", color: "#a16207", label: "On Round" },
  off_duty: { bg: "#f1f5f9", color: "#64748b", label: "Off Duty" },
};

function todayISO() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function shiftISO(isoDate, deltaDays) {
  const d = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(d.getTime())) return todayISO();
  d.setDate(d.getDate() + deltaDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export default function HospitalExecutiveDashboard({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (val) => formatCompanyMoney(val, user?.country);
  const basePrefix = staff ? "/staff/m" : "/owner/m";

  const [selectedDate, setSelectedDate] = useState(todayISO());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [ledgerFilter, setLedgerFilter] = useState("all");
  const [busyId, setBusyId] = useState(null);

  const loadLedger = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError("");
    try {
      const res = await hospitalApi.getDashboardLedger(selectedDate);
      setData(res.data || null);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load today's hospital operations.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    loadLedger();
    const timer = setInterval(() => loadLedger(true), 30000);
    return () => clearInterval(timer);
  }, [loadLedger]);

  const handleMarkPaid = async (row) => {
    if (!row?.record_id) return;
    setBusyId(row.id);
    setError("");
    try {
      if (row.record_type === "opd") {
        await hospitalApi.updateAppointmentStatus(row.record_id, { payment_status: "paid" });
      } else if (row.record_type === "lab") {
        await hospitalApi.updateLabOrder(row.record_id, { payment_status: "paid" });
      }
      setToast(`Marked ${row.reference} (${row.patient_name}) as Paid.`);
      setTimeout(() => setToast(""), 3000);
      await loadLedger(true);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not update payment status.");
    } finally {
      setBusyId(null);
    }
  };

  const summary = data?.today_summary || {
    opd_appointments_today: 0,
    waiting_count: 0,
    in_consultation_count: 0,
    completed_count: 0,
    ipd_admitted_count: 0,
    beds_occupied: 0,
    beds_total: 0,
    bed_occupancy_pct: 0,
    pending_lab_orders: 0,
    new_patients_today: 0,
    total_billed_today: 0,
    total_collected_today: 0,
    total_pending_today: 0,
  };
  const doctorFloor = data?.doctor_floor || [];
  const wardOccupancy = data?.ward_occupancy || [];
  const dailyLedger = useMemo(() => data?.daily_ledger || [], [data]);
  const ledgerTotals = data?.ledger_totals || { total_rows: 0, total_billed: 0, total_collected: 0, total_pending: 0 };

  const filteredLedger = useMemo(() => {
    return dailyLedger.filter((row) => {
      if (ledgerFilter === "all") return true;
      if (ledgerFilter === "due") return Number(row.due_amount || 0) > 0 && row.status !== "cancelled";
      return row.category === ledgerFilter;
    });
  }, [dailyLedger, ledgerFilter]);

  const filteredTotals = useMemo(() => {
    return filteredLedger.reduce(
      (acc, r) => ({
        billed: acc.billed + Number(r.billed_amount || 0),
        collected: acc.collected + Number(r.paid_amount || 0),
        pending: acc.pending + Number(r.due_amount || 0),
      }),
      { billed: 0, collected: 0, pending: 0 }
    );
  }, [filteredLedger]);

  const pulseCards = [
    {
      label: "OPD Appointments",
      value: summary.opd_appointments_today ?? 0,
      sub: `${summary.waiting_count || 0} waiting • ${summary.in_consultation_count || 0} in consult • ${summary.completed_count || 0} done`,
      accent: "#86198f",
      to: `${basePrefix}/appointments`,
    },
    {
      label: "IPD & Bed Occupancy",
      value: `${summary.beds_occupied || 0} / ${summary.beds_total || 0} Beds`,
      sub: `${summary.bed_occupancy_pct || 0}% full • ${summary.ipd_admitted_count || 0} active admissions`,
      accent: "#1d4ed8",
      to: `${basePrefix}/departments`,
    },
    {
      label: "Pending Lab Orders",
      value: summary.pending_lab_orders ?? 0,
      sub: `${summary.new_patients_today || 0} new patients registered today`,
      accent: "#0e7490",
      to: `${basePrefix}/lab_tests`,
    },
    {
      label: "Today's Collection",
      value: formatMoney(summary.total_collected_today),
      sub: `Billed ${formatMoney(summary.total_billed_today)} across OPD, IPD & Lab`,
      accent: "#047857",
      to: `${basePrefix}/reports`,
    },
    {
      label: "Pending Dues",
      value: formatMoney(summary.total_pending_today),
      sub: "Unpaid OPD tokens, labs & open stays",
      accent: summary.total_pending_today > 0 ? "#b45309" : "#64748b",
      to: "#daily-ledger",
    },
  ];

  const todayStr = todayISO();

  return (
    <Layout
      title={`Welcome back, ${formatGreetingName(user)}`}
      subtitle="Live hospital floor snapshot, ward bed capacity, and today's unified OPD, IPD & Lab register."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 18 }}>
        {/* Top Action & Date Switcher Bar */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e2e8f0",
            borderRadius: 16,
            padding: "12px 16px",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            <Link
              to={`${basePrefix}/appointments`}
              style={{
                textDecoration: "none",
                background: ACCENT,
                color: "#240729",
                borderRadius: 10,
                padding: "8px 15px",
                fontSize: 13,
                fontWeight: 800,
                boxShadow: "0 4px 12px rgba(255, 119, 255, 0.28)",
              }}
            >
              + Book OPD
            </Link>
            <Link
              to={`${basePrefix}/departments`}
              style={{
                textDecoration: "none",
                background: "#fff",
                color: "#0f172a",
                border: "1px solid #cbd5e1",
                borderRadius: 10,
                padding: "8px 14px",
                fontSize: 13,
                fontWeight: 700,
              }}
            >
              🛏️ Admit IPD
            </Link>
            <Link
              to={`${basePrefix}/lab_tests`}
              style={{
                textDecoration: "none",
                background: "#fff",
                color: "#0f172a",
                border: "1px solid #cbd5e1",
                borderRadius: 10,
                padding: "8px 14px",
                fontSize: 13,
                fontWeight: 700,
              }}
            >
              🧪 Order Lab
            </Link>
            <Link
              to={`${basePrefix}/reports`}
              style={{
                textDecoration: "none",
                background: "#fdf4ff",
                color: "#86198f",
                border: "1px solid #f0abfc",
                borderRadius: 10,
                padding: "8px 14px",
                fontSize: 13,
                fontWeight: 800,
              }}
            >
              Open Reports →
            </Link>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={() => setSelectedDate((d) => shiftISO(d, -1))}
              style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 8, padding: "6px 10px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}
              title="Previous Day"
            >
              ←
            </button>
            <input
              type="date"
              value={selectedDate}
              onChange={(e) => e.target.value && setSelectedDate(e.target.value)}
              style={{ border: "1px solid #cbd5e1", borderRadius: 8, padding: "5px 10px", fontSize: 12.5, fontWeight: 600 }}
            />
            {selectedDate !== todayStr && (
              <button
                type="button"
                onClick={() => setSelectedDate(todayStr)}
                style={{ border: `1px solid ${ACCENT}`, background: "#fdf4ff", color: "#86198f", borderRadius: 8, padding: "6px 10px", fontSize: 12, fontWeight: 700, cursor: "pointer" }}
              >
                Today
              </button>
            )}
            <button
              type="button"
              onClick={() => setSelectedDate((d) => shiftISO(d, 1))}
              style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 8, padding: "6px 10px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}
              title="Next Day"
            >
              →
            </button>
          </div>
        </div>

        {toast && (
          <div style={{ background: "#ecfdf5", border: "1px solid #a7f3d0", color: "#065f46", borderRadius: 12, padding: "10px 14px", fontSize: 13, fontWeight: 700 }}>
            ✅ {toast}
          </div>
        )}
        {error && (
          <div style={{ background: "#fef2f2", border: "1px solid #fecaca", color: "#991b1b", borderRadius: 12, padding: "10px 14px", fontSize: 13, fontWeight: 600 }}>
            ⚠️ {error}
          </div>
        )}

        {/* Daily Pulse KPI Strip */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(215px, 1fr))",
            gap: 12,
          }}
        >
          {pulseCards.map((c) => {
            const inner = (
              <div
                style={{
                  background: "#fff",
                  border: "1px solid #e2e8f0",
                  borderRadius: 15,
                  padding: "16px 18px",
                  boxShadow: "0 1px 3px rgba(15, 23, 42, 0.04)",
                  height: "100%",
                  display: "grid",
                  gap: 6,
                }}
              >
                <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>{c.label}</div>
                <div style={{ fontSize: 23, fontWeight: 800, color: c.accent }}>{c.value}</div>
                <div style={{ fontSize: 11.5, color: "#64748b" }}>{c.sub}</div>
              </div>
            );
            return c.to.startsWith("#") ? (
              <a key={c.label} href={c.to} style={{ textDecoration: "none" }}>
                {inner}
              </a>
            ) : (
              <Link key={c.label} to={c.to} style={{ textDecoration: "none" }}>
                {inner}
              </Link>
            );
          })}
        </div>

        {/* Two-Column Live OPD Doctor Floor + Ward Occupancy */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))",
            gap: 16,
          }}
        >
          {/* Left: Live OPD Doctor Floor */}
          <div
            style={{
              background: "#fff",
              border: "1px solid #e2e8f0",
              borderRadius: 16,
              padding: 18,
              display: "grid",
              gap: 12,
              alignContent: "start",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 800, color: "#0f172a" }}>🩺 Live OPD Doctor Floor</h3>
                <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>Doctor queue load &amp; today's OPD fee collection</div>
              </div>
              <Link to={`${basePrefix}/doctors`} style={{ fontSize: 12, fontWeight: 700, color: "#86198f", textDecoration: "none" }}>
                Doctors →
              </Link>
            </div>

            {loading ? (
              <div style={{ fontSize: 13, color: "#64748b", padding: "12px 0" }}>Loading doctor floor...</div>
            ) : doctorFloor.length === 0 ? (
              <div style={{ fontSize: 13, color: "#64748b", padding: "12px 0" }}>
                No active doctors listed yet. Add specialists in Doctors &amp; Schedules.
              </div>
            ) : (
              <div style={{ display: "grid", gap: 9 }}>
                {doctorFloor.slice(0, 6).map((doc) => {
                  const st = DOC_STATUS_BADGE[doc.availability_status] || DOC_STATUS_BADGE.available;
                  return (
                    <div
                      key={doc.doctor_id}
                      style={{
                        border: "1px solid #e2e8f0",
                        borderRadius: 12,
                        padding: "11px 13px",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 10,
                        flexWrap: "wrap",
                      }}
                    >
                      <div style={{ display: "grid", gap: 2 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 7, flexWrap: "wrap" }}>
                          <span style={{ fontWeight: 800, fontSize: 13.5, color: "#0f172a" }}>{doc.full_name}</span>
                          <span style={{ fontSize: 10.5, fontWeight: 700, background: st.bg, color: st.color, padding: "2px 8px", borderRadius: 999 }}>
                            {st.label}
                          </span>
                        </div>
                        <div style={{ fontSize: 11.5, color: "#64748b" }}>
                          {[doc.department_name || doc.specialization, doc.room_number, doc.working_hours].filter(Boolean).join(" • ")}
                        </div>
                      </div>
                      <div style={{ textAlign: "right" }}>
                        <div style={{ fontSize: 12.5, fontWeight: 800, color: "#047857" }}>{formatMoney(doc.collected_today)}</div>
                        <div style={{ fontSize: 11, color: "#64748b" }}>
                          {doc.total_appointments} visits ({doc.waiting_count} waiting)
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: Ward Bed Occupancy */}
          <div
            style={{
              background: "#fff",
              border: "1px solid #e2e8f0",
              borderRadius: 16,
              padding: 18,
              display: "grid",
              gap: 12,
              alignContent: "start",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 15.5, fontWeight: 800, color: "#0f172a" }}>🏥 Ward &amp; Bed Occupancy</h3>
                <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>Live occupied vs available beds by ward</div>
              </div>
              <Link to={`${basePrefix}/departments`} style={{ fontSize: 12, fontWeight: 700, color: "#86198f", textDecoration: "none" }}>
                Live Bed Map →
              </Link>
            </div>

            {loading ? (
              <div style={{ fontSize: 13, color: "#64748b", padding: "12px 0" }}>Loading wards...</div>
            ) : wardOccupancy.length === 0 ? (
              <div style={{ fontSize: 13, color: "#64748b", padding: "12px 0" }}>
                No wards configured yet. Create wards and beds under Departments &amp; Wards.
              </div>
            ) : (
              <div style={{ display: "grid", gap: 10 }}>
                {wardOccupancy.map((w) => {
                  const pct = Math.min(100, Math.max(0, Number(w.occupancy_pct || 0)));
                  const barColor = pct >= 85 ? "#ef4444" : pct >= 60 ? "#f59e0b" : "#10b981";
                  return (
                    <div
                      key={w.ward_id}
                      style={{
                        border: "1px solid #e2e8f0",
                        borderRadius: 12,
                        padding: "11px 13px",
                        display: "grid",
                        gap: 6,
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                        <div>
                          <span style={{ fontWeight: 800, fontSize: 13.5, color: "#0f172a" }}>{w.name}</span>
                          <span style={{ fontSize: 11.5, color: "#64748b", marginLeft: 8 }}>
                            {w.ward_type_label}{w.department_name ? ` • ${w.department_name}` : ""}
                          </span>
                        </div>
                        <span style={{ fontSize: 12, fontWeight: 800, color: "#0f172a" }}>
                          {w.occupied_beds} / {w.total_beds} occupied ({pct}%)
                        </span>
                      </div>
                      <div style={{ height: 7, background: "#f1f5f9", borderRadius: 999, overflow: "hidden" }}>
                        <div style={{ width: `${pct}%`, height: "100%", background: barColor, borderRadius: 999 }} />
                      </div>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "#64748b" }}>
                        <span>{w.available_beds} beds ready</span>
                        <span>Rate: {formatMoney(w.daily_bed_rate)}/day</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Today's Hospital Register (Daily Ledger) */}
        <div
          id="daily-ledger"
          style={{
            background: "#fff",
            border: "1px solid #e2e8f0",
            borderRadius: 16,
            overflow: "hidden",
          }}
        >
          <div
            style={{
              padding: "16px 18px",
              borderBottom: "1px solid #e2e8f0",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
            }}
          >
            <div>
              <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800, color: "#0f172a" }}>
                📒 Today's Hospital Register ({selectedDate})
              </h3>
              <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>
                Unified chronological ledger for OPD tokens, IPD admissions/discharges, and Lab orders ({ledgerTotals.total_rows} entries)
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
                      border: active ? `1.5px solid ${ACCENT}` : "1px solid #e2e8f0",
                      background: active ? "#fdf4ff" : "#fff",
                      color: active ? "#86198f" : "#475569",
                      borderRadius: 999,
                      padding: "6px 13px",
                      fontSize: 12,
                      fontWeight: 700,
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
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>
              Loading today's hospital register...
            </div>
          ) : filteredLedger.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>
              No register entries match this filter for {selectedDate}.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "10px 14px" }}>Time</th>
                    <th style={{ padding: "10px 14px" }}>Ref / Token</th>
                    <th style={{ padding: "10px 14px" }}>Category</th>
                    <th style={{ padding: "10px 14px" }}>Patient</th>
                    <th style={{ padding: "10px 14px" }}>Doctor / Ward</th>
                    <th style={{ padding: "10px 14px" }}>Service / Note</th>
                    <th style={{ padding: "10px 14px" }}>Status</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Billed</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Paid</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Due</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredLedger.map((row) => {
                    const cat = CATEGORY_BADGES[row.category] || CATEGORY_BADGES.OPD;
                    const st = ROW_STATUS_BADGES[row.status] || { bg: "#f1f5f9", color: "#334155", label: row.status_label || row.status };
                    const canMarkPaid =
                      (row.record_type === "opd" || row.record_type === "lab") &&
                      row.payment_status === "unpaid" &&
                      Number(row.due_amount || 0) > 0;
                    return (
                      <tr key={row.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                        <td style={{ padding: "11px 14px", whiteSpace: "nowrap", color: "#475569", fontWeight: 600 }}>
                          {row.time_label}
                        </td>
                        <td style={{ padding: "11px 14px", fontWeight: 800, color: "#0f172a", whiteSpace: "nowrap" }}>
                          {row.reference}
                        </td>
                        <td style={{ padding: "11px 14px" }}>
                          <span style={{ fontSize: 11, fontWeight: 800, background: cat.bg, color: cat.color, border: `1px solid ${cat.border}`, padding: "2px 8px", borderRadius: 999 }}>
                            {row.category}
                          </span>
                        </td>
                        <td style={{ padding: "11px 14px" }}>
                          <div style={{ fontWeight: 700, color: "#0f172a" }}>{row.patient_name}</div>
                          <div style={{ fontSize: 11, color: "#64748b" }}>
                            {[row.patient_mrn, row.patient_phone].filter(Boolean).join(" • ") || "—"}
                          </div>
                        </td>
                        <td style={{ padding: "11px 14px", color: "#334155", fontWeight: 600 }}>
                          {row.doctor_or_ward}
                        </td>
                        <td style={{ padding: "11px 14px", color: "#475569", maxWidth: 220 }}>
                          {row.service_detail}
                        </td>
                        <td style={{ padding: "11px 14px" }}>
                          <span style={{ fontSize: 11, fontWeight: 700, background: st.bg, color: st.color, padding: "3px 9px", borderRadius: 999 }}>
                            {st.label}
                          </span>
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 700, color: "#0f172a", whiteSpace: "nowrap" }}>
                          {formatMoney(row.billed_amount)}
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 700, color: "#047857", whiteSpace: "nowrap" }}>
                          {formatMoney(row.paid_amount)}
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 700, color: row.due_amount > 0 ? "#b45309" : "#64748b", whiteSpace: "nowrap" }}>
                          {formatMoney(row.due_amount)}
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", whiteSpace: "nowrap" }}>
                          {canMarkPaid ? (
                            <button
                              type="button"
                              disabled={busyId === row.id}
                              onClick={() => handleMarkPaid(row)}
                              style={{
                                border: "1px solid #a7f3d0",
                                background: "#ecfdf5",
                                color: "#047857",
                                borderRadius: 7,
                                padding: "5px 10px",
                                fontSize: 11.5,
                                fontWeight: 800,
                                cursor: "pointer",
                              }}
                            >
                              {busyId === row.id ? "..." : "Mark Paid"}
                            </button>
                          ) : row.payment_status === "paid" ? (
                            <span style={{ fontSize: 11.5, fontWeight: 700, color: "#047857" }}>Paid ✓</span>
                          ) : (
                            <span style={{ fontSize: 11.5, color: "#94a3b8" }}>—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot>
                  <tr style={{ background: "#fdf4ff", borderTop: "2px solid #f0abfc", fontWeight: 800, fontSize: 13 }}>
                    <td colSpan={7} style={{ padding: "12px 14px", color: "#240729" }}>
                      Totals ({filteredLedger.length} {filteredLedger.length === 1 ? "entry" : "entries"})
                    </td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#0f172a" }}>
                      {formatMoney(filteredTotals.billed)}
                    </td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#047857" }}>
                      {formatMoney(filteredTotals.collected)}
                    </td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#b45309" }}>
                      {formatMoney(filteredTotals.pending)}
                    </td>
                    <td />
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
