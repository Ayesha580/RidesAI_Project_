import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { clinicApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const STATUS_BADGE = {
  scheduled: { bg: "#e0f2fe", color: "#075985", label: "Scheduled" },
  checked_in: { bg: "#fef3c7", color: "#92400e", label: "Checked In" },
  in_consultation: { bg: "#ede9fe", color: "#5b21b6", label: "In Consultation" },
  completed: { bg: "#dcfce7", color: "#166534", label: "Completed" },
  cancelled: { bg: "#f3f4f6", color: "#4b5563", label: "Cancelled" },
  no_show: { bg: "#fee2e2", color: "#991b1b", label: "No Show" },
};

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

export default function ClinicAppointments({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const basePrefix = staff ? "/staff/m" : "/owner/m";
  const navigate = useNavigate();
  const [selectedDate, setSelectedDate] = useState(todayIso());
  const [doctorFilter, setDoctorFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");

  const [doctors, setDoctors] = useState([]);
  const [services, setServices] = useState([]);
  const [queueData, setQueueData] = useState({ kpis: {}, doctors_queue: [] });
  const [appointments, setAppointments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);

  // Booking Modal
  const [showBookModal, setShowBookModal] = useState(false);
  const [bookForm, setBookForm] = useState({
    doctor_id: "",
    visit_type: "new",
    service_id: "",
    patient_name: "",
    patient_phone: "",
    appointment_date: todayIso(),
    appointment_time: "",
    fee: "1500",
    payment_status: "unpaid",
    notes: "",
  });
  const [savingBook, setSavingBook] = useState(false);
  const [slotInfo, setSlotInfo] = useState(null);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [bookError, setBookError] = useState("");
  const [bookSuggestions, setBookSuggestions] = useState([]);

  useEffect(() => {
    if (!showBookModal || !bookForm.doctor_id || !bookForm.appointment_date) {
      setSlotInfo(null);
      return;
    }
    let cancelled = false;
    const fetchSlots = async () => {
      setLoadingSlots(true);
      try {
        const res = await clinicApi.getDoctorSlots(bookForm.doctor_id, bookForm.appointment_date);
        if (cancelled) return;
        const info = res.data;
        setSlotInfo(info);
        if (info?.has_configured_hours) {
          setBookForm((prev) => {
            const stillFree = (info.available_slots || []).some((s) => s.time === prev.appointment_time);
            return stillFree ? prev : { ...prev, appointment_time: "" };
          });
        }
      } catch {
        if (!cancelled) setSlotInfo(null);
      } finally {
        if (!cancelled) setLoadingSlots(false);
      }
    };
    fetchSlots();
    return () => {
      cancelled = true;
    };
  }, [showBookModal, bookForm.doctor_id, bookForm.appointment_date]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const apptParams = {
        date: selectedDate || "all",
      };
      if (doctorFilter !== "all") apptParams.doctor_id = doctorFilter;
      if (statusFilter !== "all") apptParams.status = statusFilter;
      if (search.trim()) apptParams.search = search.trim();

      const [dRes, sRes, qRes, aRes] = await Promise.all([
        clinicApi.listDoctors({ active_only: 1 }),
        clinicApi.listServices({ active_only: 1 }),
        clinicApi.getQueueSummary(selectedDate || todayIso()),
        clinicApi.listAppointments(apptParams),
      ]);
      const docs = dRes.data?.results || [];
      const srvs = sRes.data?.results || [];
      setDoctors(docs);
      setServices(srvs);
      setQueueData(qRes.data || { kpis: {}, doctors_queue: [] });
      setAppointments(aRes.data?.results || []);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load clinic appointments & live token queue.");
    } finally {
      setLoading(false);
    }
  }, [selectedDate, doctorFilter, statusFilter, search]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const computeSuggestedFee = (docId, vType, srvId, docsList = doctors, srvsList = services) => {
    if (srvId) {
      const srv = srvsList.find((s) => String(s.id) === String(srvId));
      if (srv) return String(srv.price ?? 0);
    }
    const doc = docsList.find((d) => String(d.id) === String(docId));
    if (!doc) return "0";
    return vType === "follow_up"
      ? String(doc.follow_up_fee ?? 0)
      : String(doc.consultation_fee ?? 0);
  };

  const openBookModal = () => {
    const firstDoc = doctors[0];
    setBookError("");
    setBookSuggestions([]);
    setBookForm({
      doctor_id: firstDoc ? String(firstDoc.id) : "",
      visit_type: "new",
      service_id: "",
      patient_name: "",
      patient_phone: "",
      appointment_date: selectedDate || todayIso(),
      appointment_time: "",
      fee: firstDoc ? String(firstDoc.consultation_fee ?? 1500) : "1500",
      payment_status: "unpaid",
      notes: "",
    });
    setShowBookModal(true);
  };

  const handleBookField = (field, val) => {
    setBookError("");
    setBookSuggestions([]);
    setBookForm((prev) => {
      const next = { ...prev, [field]: val };
      if (["doctor_id", "visit_type", "service_id"].includes(field)) {
        next.fee = computeSuggestedFee(next.doctor_id, next.visit_type, next.service_id);
      }
      return next;
    });
  };

  const handleBookSubmit = async (e) => {
    e.preventDefault();
    if (!bookForm.doctor_id || !bookForm.patient_name.trim()) return;
    setSavingBook(true);
    setBookError("");
    setBookSuggestions([]);
    try {
      await clinicApi.bookAppointment({
        doctor_id: Number(bookForm.doctor_id),
        visit_type: bookForm.visit_type,
        service_id: bookForm.service_id ? Number(bookForm.service_id) : null,
        patient_name: bookForm.patient_name.trim(),
        patient_phone: bookForm.patient_phone.trim(),
        appointment_date: bookForm.appointment_date || todayIso(),
        appointment_time: bookForm.appointment_time || null,
        fee: Number(bookForm.fee || 0),
        payment_status: bookForm.payment_status,
        notes: bookForm.notes.trim(),
      });
      setShowBookModal(false);
      await loadAll();
    } catch (err) {
      const data = err?.response?.data;
      setBookError(data?.detail || data?.error || "Could not book appointment.");
      setBookSuggestions(Array.isArray(data?.suggested_slots) ? data.suggested_slots : []);
      if (bookForm.doctor_id && bookForm.appointment_date) {
        clinicApi
          .getDoctorSlots(bookForm.doctor_id, bookForm.appointment_date)
          .then((r) => setSlotInfo(r.data))
          .catch(() => {});
      }
    } finally {
      setSavingBook(false);
    }
  };

  const handlePatchAppt = async (id, patch) => {
    setBusyId(id);
    try {
      await clinicApi.patchAppointment(id, patch);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not update appointment.");
    } finally {
      setBusyId(null);
    }
  };

  const kpis = queueData.kpis || {};
  const docsQueue = queueData.doctors_queue || [];

  return (
    <Layout title="Clinic Appointments & Token Queue">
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
              Clinic Appointments &amp; Live Token Queue
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Atomic per-doctor daily token numbers, auto-linked patients, and 1-click consultation queue.
            </p>
          </div>
          <button
            type="button"
            onClick={openBookModal}
            style={{
              background: ACCENT,
              color: "#111827",
              border: "none",
              borderRadius: 10,
              padding: "10px 18px",
              fontWeight: 700,
              fontSize: 13,
              cursor: "pointer",
            }}
          >
            + Book Appointment
          </button>
        </div>

        {/* KPI Strip */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(185px, 1fr))",
            gap: 14,
            marginBottom: 20,
          }}
        >
          {[
            { label: "Scheduled", value: kpis.total_scheduled ?? 0, accent: "#075985" },
            { label: "Checked In / Waiting", value: kpis.checked_in ?? 0, accent: "#b45309" },
            { label: "In Consultation", value: kpis.in_consultation ?? 0, accent: "#6d28d9" },
            { label: "Completed", value: kpis.completed ?? 0, accent: "#047857" },
            { label: "Day's Total Fees", value: formatMoney(kpis.today_revenue), accent: "#111827" },
          ].map((k) => (
            <div key={k.label} style={cardStyle}>
              <div style={{ fontSize: 12, fontWeight: 600, color: "#6b7280", marginBottom: 5 }}>{k.label}</div>
              <div style={{ fontSize: 23, fontWeight: 800, color: k.accent }}>{k.value}</div>
            </div>
          ))}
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

        {/* Live Token Queue Per Doctor */}
        <div style={{ marginBottom: 22 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <h2 style={{ margin: 0, fontSize: 16, fontWeight: 700, color: "#111827" }}>
              Live Doctor Token Queue ({selectedDate})
            </h2>
            <input
              type="date"
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value)}
              style={{
                padding: "7px 12px",
                borderRadius: 9,
                border: "1px solid #d1d5db",
                fontSize: 13,
                background: "#fff",
              }}
            />
          </div>

          {docsQueue.length === 0 ? (
            <div style={cardStyle}>No active clinic doctors configured yet.</div>
          ) : (
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fill, minmax(290px, 1fr))",
                gap: 14,
              }}
            >
              {docsQueue.map((dq) => (
                <div key={dq.doctor_id} style={cardStyle}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 10 }}>
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 15, color: "#111827" }}>{dq.doctor_name}</div>
                      <div style={{ fontSize: 12, color: "#6b7280" }}>
                        {dq.specialization} {dq.room_number ? `· ${dq.room_number}` : ""}
                      </div>
                    </div>
                    <div style={{ textAlign: "right", fontSize: 11, color: "#6b7280" }}>
                      <div>Waiting: <strong>{dq.waiting_count}</strong></div>
                      <div>Done: <strong>{dq.completed_count}</strong></div>
                    </div>
                  </div>

                  {/* Now Serving */}
                  <div
                    style={{
                      background: dq.now_serving ? "rgba(255,119,255,0.16)" : "#f9fafb",
                      border: dq.now_serving ? `1px solid ${ACCENT}` : "1px solid #e5e7eb",
                      borderRadius: 10,
                      padding: 10,
                      marginBottom: 8,
                    }}
                  >
                    <div style={{ fontSize: 10, fontWeight: 700, textTransform: "uppercase", color: "#5b21b6" }}>
                      Now Serving
                    </div>
                    {dq.now_serving ? (
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 4, gap: 6, flexWrap: "wrap" }}>
                        <div>
                          <strong>#{dq.now_serving.token_number}</strong> {dq.now_serving.patient_name}
                          {dq.now_serving.patient_code && (
                            <span style={{ marginLeft: 5, fontSize: 10, fontWeight: 700, color: "#6d28d9" }}>
                              {dq.now_serving.patient_code}
                            </span>
                          )}
                        </div>
                        <div style={{ display: "flex", gap: 4 }}>
                          <button
                            type="button"
                            onClick={() =>
                              navigate(
                                `${basePrefix}/prescriptions?patient_id=${dq.now_serving.patient_id || ""}&doctor_id=${dq.doctor_id}&appointment_id=${dq.now_serving.id}`
                              )
                            }
                            style={miniBtn("#ede9fe", "#5b21b6")}
                          >
                            Write Rx
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              navigate(
                                `${basePrefix}/billing?patient_id=${dq.now_serving.patient_id || ""}&appointment_id=${dq.now_serving.id}`
                              )
                            }
                            style={miniBtn("#ecfdf5", "#047857")}
                          >
                            Create Bill
                          </button>
                          <button
                            type="button"
                            disabled={busyId === dq.now_serving.id}
                            onClick={() => handlePatchAppt(dq.now_serving.id, { status: "completed" })}
                            style={miniBtn("#16a34a", "#fff")}
                          >
                            Complete
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div style={{ fontSize: 12, color: "#9ca3af", marginTop: 3 }}>Idle — no patient in room</div>
                    )}
                  </div>

                  {/* Next Token */}
                  <div
                    style={{
                      background: "#f9fafb",
                      border: "1px solid #e5e7eb",
                      borderRadius: 10,
                      padding: 10,
                    }}
                  >
                    <div style={{ fontSize: 10, fontWeight: 700, textTransform: "uppercase", color: "#6b7280" }}>
                      Next in Queue
                    </div>
                    {dq.next_token ? (
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 4 }}>
                        <div style={{ fontSize: 13 }}>
                          <strong>#{dq.next_token.token_number}</strong> {dq.next_token.patient_name}
                        </div>
                        <div style={{ display: "flex", gap: 5 }}>
                          {dq.next_token.status === "scheduled" && (
                            <button
                              type="button"
                              disabled={busyId === dq.next_token.id}
                              onClick={() => handlePatchAppt(dq.next_token.id, { status: "checked_in" })}
                              style={miniBtn("#fef3c7", "#92400e")}
                            >
                              Check In
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busyId === dq.next_token.id}
                            onClick={() => handlePatchAppt(dq.next_token.id, { status: "in_consultation" })}
                            style={miniBtn(ACCENT, "#111827")}
                          >
                            Start
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div style={{ fontSize: 12, color: "#9ca3af", marginTop: 3 }}>Queue clear</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* All Appointments Filter Bar + Table */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e5e7eb",
            borderRadius: 14,
            overflow: "hidden",
          }}
        >
          <div
            style={{
              padding: "14px 16px",
              borderBottom: "1px solid #e5e7eb",
              display: "flex",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: 10,
              alignItems: "center",
            }}
          >
            <div style={{ fontWeight: 700, fontSize: 15, color: "#111827" }}>
              Appointments Schedule ({appointments.length})
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <select
                value={doctorFilter}
                onChange={(e) => setDoctorFilter(e.target.value)}
                style={filterSelectStyle}
              >
                <option value="all">All Doctors</option>
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name}
                  </option>
                ))}
              </select>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                style={filterSelectStyle}
              >
                <option value="all">All Statuses</option>
                <option value="scheduled">Scheduled</option>
                <option value="checked_in">Checked In</option>
                <option value="in_consultation">In Consultation</option>
                <option value="completed">Completed</option>
                <option value="cancelled">Cancelled</option>
                <option value="no_show">No Show</option>
              </select>
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search patient, code, phone..."
                style={{ ...filterSelectStyle, minWidth: 200 }}
              />
            </div>
          </div>

          {loading ? (
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>Loading appointments...</div>
          ) : appointments.length === 0 ? (
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>
              No appointments match the selected filters.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Token</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Patient</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Doctor &amp; Service</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Date / Time</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Fee</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563" }}>Status</th>
                    <th style={{ padding: "11px 14px", color: "#4b5563", textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {appointments.map((a) => {
                    const badge = STATUS_BADGE[a.status] || STATUS_BADGE.scheduled;
                    const isBusy = busyId === a.id;
                    return (
                      <tr key={a.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                        <td style={{ padding: "12px 14px", fontWeight: 800, color: "#111827" }}>
                          #{a.token_number}
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 700, color: "#111827" }}>
                            {a.patient_name}{" "}
                            {a.patient_code && (
                              <span
                                style={{
                                  fontSize: 11,
                                  fontWeight: 700,
                                  color: "#5b21b6",
                                  background: "rgba(255,119,255,0.16)",
                                  padding: "2px 7px",
                                  borderRadius: 6,
                                  marginLeft: 4,
                                }}
                              >
                                {a.patient_code}
                              </span>
                            )}
                          </div>
                          <div style={{ fontSize: 12, color: "#6b7280" }}>
                            {a.patient_phone || "—"} · {a.source_label}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 600, color: "#111827" }}>{a.doctor_name}</div>
                          <div style={{ fontSize: 12, color: "#6b7280" }}>
                            {a.visit_type_label}
                            {a.service_name ? ` · ${a.service_name}` : ""}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div>{a.appointment_date}</div>
                          <div style={{ fontSize: 12, color: "#6b7280" }}>{a.appointment_time || "Walk-in"}</div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 700 }}>{formatMoney(a.fee)}</div>
                          <span
                            style={{
                              fontSize: 11,
                              fontWeight: 700,
                              color: a.payment_status === "paid" ? "#047857" : "#b45309",
                            }}
                          >
                            {a.payment_status === "paid" ? "Paid" : "Unpaid"}
                          </span>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <span
                            style={{
                              display: "inline-block",
                              padding: "4px 10px",
                              borderRadius: 999,
                              fontSize: 11,
                              fontWeight: 700,
                              background: badge.bg,
                              color: badge.color,
                            }}
                          >
                            {badge.label}
                          </span>
                        </td>
                        <td style={{ padding: "12px 14px", textAlign: "right" }}>
                          <div style={{ display: "inline-flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                            {a.status === "scheduled" && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handlePatchAppt(a.id, { status: "checked_in" })}
                                style={miniBtn("#fef3c7", "#92400e")}
                              >
                                Check In
                              </button>
                            )}
                            {["scheduled", "checked_in"].includes(a.status) && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handlePatchAppt(a.id, { status: "in_consultation" })}
                                style={miniBtn("#ede9fe", "#5b21b6")}
                              >
                                Start
                              </button>
                            )}
                            {a.status === "in_consultation" && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handlePatchAppt(a.id, { status: "completed" })}
                                style={miniBtn("#dcfce7", "#166534")}
                              >
                                Complete
                              </button>
                            )}
                            {a.status !== "cancelled" && a.status !== "no_show" && (
                              <>
                                <button
                                  type="button"
                                  onClick={() =>
                                    navigate(
                                      `${basePrefix}/prescriptions?patient_id=${a.patient_id || ""}&doctor_id=${a.doctor_id || ""}&appointment_id=${a.id}`
                                    )
                                  }
                                  style={miniBtn("rgba(255,119,255,0.2)", "#111827")}
                                >
                                  Write Rx
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    navigate(
                                      `${basePrefix}/billing?patient_id=${a.patient_id || ""}&appointment_id=${a.id}`
                                    )
                                  }
                                  style={miniBtn("#e0f2fe", "#075985")}
                                >
                                  Create Bill
                                </button>
                              </>
                            )}
                            {a.payment_status !== "paid" && a.status !== "cancelled" && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handlePatchAppt(a.id, { payment_status: "paid" })}
                                style={miniBtn("#ecfdf5", "#047857")}
                              >
                                Mark Paid
                              </button>
                            )}
                            {!["completed", "cancelled", "no_show"].includes(a.status) && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handlePatchAppt(a.id, { status: "cancelled" })}
                                style={miniBtn("#fee2e2", "#991b1b")}
                              >
                                Cancel
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Book Appointment Modal */}
      {showBookModal && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 520 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>Book Clinic Appointment</h2>
              <button type="button" onClick={() => setShowBookModal(false)} style={closeBtnStyle}>
                ✕
              </button>
            </div>
            {bookError && (
              <div
                style={{
                  background: "#fef2f2",
                  border: "1px solid #fecaca",
                  color: "#991b1b",
                  padding: "9px 12px",
                  borderRadius: 9,
                  marginBottom: 12,
                  fontSize: 12,
                }}
              >
                <div style={{ fontWeight: 700 }}>{bookError}</div>
                {bookSuggestions.length > 0 && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6, alignItems: "center" }}>
                    <span>Nearest open slots:</span>
                    {bookSuggestions.map((s) => (
                      <button
                        key={s.time}
                        type="button"
                        onClick={() => handleBookField("appointment_time", s.time)}
                        style={{
                          background: "#fff",
                          border: `1px solid ${ACCENT}`,
                          borderRadius: 999,
                          padding: "2px 9px",
                          fontSize: 11,
                          fontWeight: 700,
                          color: "#111827",
                          cursor: "pointer",
                        }}
                      >
                        {s.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
            <form onSubmit={handleBookSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div>
                <label style={labelStyle}>Doctor</label>
                <select
                  required
                  value={bookForm.doctor_id}
                  onChange={(e) => handleBookField("doctor_id", e.target.value)}
                  style={inputStyle}
                >
                  {doctors.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.full_name} ({d.specialization}) — {formatMoney(d.consultation_fee)}
                    </option>
                  ))}
                </select>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Visit Type</label>
                  <select
                    value={bookForm.visit_type}
                    onChange={(e) => handleBookField("visit_type", e.target.value)}
                    style={inputStyle}
                  >
                    <option value="new">New Visit</option>
                    <option value="follow_up">Follow-Up</option>
                    <option value="procedure">Procedure</option>
                  </select>
                </div>
                <div>
                  <label style={labelStyle}>Service / Procedure (Optional)</label>
                  <select
                    value={bookForm.service_id}
                    onChange={(e) => handleBookField("service_id", e.target.value)}
                    style={inputStyle}
                  >
                    <option value="">Doctor Consultation Only</option>
                    {services.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({formatMoney(s.price)})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Patient Full Name</label>
                  <input
                    required
                    value={bookForm.patient_name}
                    onChange={(e) => handleBookField("patient_name", e.target.value)}
                    placeholder="Fatima Zahra"
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Patient Phone (auto-links CLN ID)</label>
                  <input
                    value={bookForm.patient_phone}
                    onChange={(e) => handleBookField("patient_phone", e.target.value)}
                    placeholder="+923001234567"
                    style={inputStyle}
                  />
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Date</label>
                  <input
                    type="date"
                    required
                    value={bookForm.appointment_date}
                    onChange={(e) => handleBookField("appointment_date", e.target.value)}
                    style={inputStyle}
                  />
                </div>
                {!slotInfo?.has_configured_hours ? (
                  <div>
                    <label style={labelStyle}>Time (Optional)</label>
                    <input
                      type="time"
                      value={bookForm.appointment_time}
                      onChange={(e) => handleBookField("appointment_time", e.target.value)}
                      style={inputStyle}
                    />
                  </div>
                ) : (
                  <div style={{ display: "flex", flexDirection: "column", justifyContent: "flex-end" }}>
                    <div
                      style={{
                        background: "#faf5ff",
                        border: "1px solid #e9d5ff",
                        borderRadius: 8,
                        padding: "8px 10px",
                        fontSize: 11,
                        color: "#5b21b6",
                        fontWeight: 600,
                      }}
                    >
                      {slotInfo.working_hours} · {slotInfo.slot_duration_minutes}m slots
                      {" "}({slotInfo.available_slots?.length || 0} open)
                    </div>
                  </div>
                )}
              </div>

              {/* Interactive Slot Picker Grid */}
              {slotInfo && (
                <div>
                  {!slotInfo.is_working_day ? (
                    <div
                      style={{
                        background: "#fffbeb",
                        border: "1px solid #fde68a",
                        borderRadius: 9,
                        padding: "9px 12px",
                        fontSize: 12,
                        color: "#92400e",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 8,
                        flexWrap: "wrap",
                      }}
                    >
                      <span>
                        Doctor is off on {slotInfo.weekday} ({slotInfo.date}).
                      </span>
                      {slotInfo.next_working_date && (
                        <button
                          type="button"
                          onClick={() => handleBookField("appointment_date", slotInfo.next_working_date)}
                          style={{
                            background: "#fef3c7",
                            border: "1px solid #f59e0b",
                            borderRadius: 7,
                            padding: "4px 9px",
                            fontSize: 11,
                            fontWeight: 700,
                            color: "#92400e",
                            cursor: "pointer",
                          }}
                        >
                          Jump to {slotInfo.next_working_date}
                        </button>
                      )}
                    </div>
                  ) : slotInfo.has_configured_hours && (
                    <div>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 5 }}>
                        <label style={{ ...labelStyle, marginBottom: 0 }}>
                          Select Time Slot {bookForm.appointment_time ? `(${bookForm.appointment_time})` : "(auto-assigns earliest if blank)"}
                        </label>
                        {loadingSlots && <span style={{ fontSize: 11, color: "#6b7280" }}>Refreshing...</span>}
                      </div>
                      <div
                        style={{
                          display: "grid",
                          gridTemplateColumns: "repeat(auto-fill, minmax(84px, 1fr))",
                          gap: 6,
                          maxHeight: 155,
                          overflowY: "auto",
                          padding: 4,
                          border: "1px solid #e5e7eb",
                          borderRadius: 9,
                          background: "#fafafa",
                        }}
                      >
                        {(slotInfo.slots || []).map((s) => {
                          const selected = bookForm.appointment_time === s.time;
                          return (
                            <button
                              key={s.time}
                              type="button"
                              disabled={!s.available}
                              title={s.available ? `Select ${s.label}` : "Already booked"}
                              onClick={() =>
                                handleBookField("appointment_time", selected ? "" : s.time)
                              }
                              style={{
                                padding: "6px 4px",
                                borderRadius: 7,
                                fontSize: 11,
                                fontWeight: selected ? 800 : 600,
                                border: selected
                                  ? `1.5px solid ${ACCENT}`
                                  : s.available
                                  ? "1px solid #d1d5db"
                                  : "1px solid #e5e7eb",
                                background: selected
                                  ? ACCENT
                                  : s.available
                                  ? "#fff"
                                  : "#f3f4f6",
                                color: s.available ? "#111827" : "#9ca3af",
                                textDecoration: s.available ? "none" : "line-through",
                                cursor: s.available ? "pointer" : "not-allowed",
                              }}
                            >
                              {s.label}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Fee ({currLabel})</label>
                  <input
                    type="number"
                    min="0"
                    value={bookForm.fee}
                    onChange={(e) => handleBookField("fee", e.target.value)}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Payment Status</label>
                  <select
                    value={bookForm.payment_status}
                    onChange={(e) => handleBookField("payment_status", e.target.value)}
                    style={inputStyle}
                  >
                    <option value="unpaid">Unpaid</option>
                    <option value="paid">Paid</option>
                  </select>
                </div>
              </div>
              <div>
                <label style={labelStyle}>Notes / Symptoms</label>
                <input
                  value={bookForm.notes}
                  onChange={(e) => handleBookField("notes", e.target.value)}
                  placeholder="Fever, follow-up, procedure notes..."
                  style={inputStyle}
                />
              </div>
              <button
                type="submit"
                disabled={
                  savingBook ||
                  (slotInfo && !slotInfo.is_working_day) ||
                  (slotInfo?.has_configured_hours && (slotInfo.available_slots || []).length === 0)
                }
                style={{
                  marginTop: 6,
                  background: ACCENT,
                  color: "#111827",
                  border: "none",
                  borderRadius: 10,
                  padding: "10px 16px",
                  fontWeight: 700,
                  fontSize: 13,
                  cursor:
                    savingBook ||
                    (slotInfo && !slotInfo.is_working_day) ||
                    (slotInfo?.has_configured_hours && (slotInfo.available_slots || []).length === 0)
                      ? "not-allowed"
                      : "pointer",
                  opacity:
                    savingBook ||
                    (slotInfo && !slotInfo.is_working_day) ||
                    (slotInfo?.has_configured_hours && (slotInfo.available_slots || []).length === 0)
                      ? 0.55
                      : 1,
                }}
              >
                {savingBook ? "Booking..." : "Confirm Appointment & Issue Token"}
              </button>
            </form>
          </div>
        </div>
      )}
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

const miniBtn = (bg, color) => ({
  background: bg,
  color,
  border: "none",
  borderRadius: 7,
  padding: "5px 9px",
  fontSize: 11,
  fontWeight: 700,
  cursor: "pointer",
});

const filterSelectStyle = {
  padding: "7px 11px",
  borderRadius: 9,
  border: "1px solid #d1d5db",
  fontSize: 12,
  background: "#fff",
};

const modalOverlayStyle = {
  position: "fixed",
  inset: 0,
  background: "rgba(17,24,39,0.45)",
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  zIndex: 1000,
  padding: 16,
};

const modalBoxStyle = {
  background: "#fff",
  borderRadius: 16,
  padding: 22,
  width: "100%",
  maxHeight: "92vh",
  overflowY: "auto",
  boxShadow: "0 20px 50px rgba(0,0,0,0.18)",
};

const closeBtnStyle = {
  background: "#f3f4f6",
  border: "none",
  borderRadius: 8,
  width: 28,
  height: 28,
  cursor: "pointer",
  fontWeight: 700,
};

const labelStyle = {
  display: "block",
  fontSize: 12,
  fontWeight: 600,
  color: "#374151",
  marginBottom: 4,
};

const inputStyle = {
  width: "100%",
  padding: "8px 11px",
  borderRadius: 8,
  border: "1px solid #d1d5db",
  fontSize: 13,
  boxSizing: "border-box",
};
