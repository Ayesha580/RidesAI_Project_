import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { clinicApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";
const ALL_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const SERVICE_CATEGORIES = [
  { key: "all", label: "All Categories" },
  { key: "consultation", label: "Consultation" },
  { key: "procedure", label: "Procedure" },
  { key: "diagnostic", label: "Diagnostic" },
  { key: "follow_up", label: "Follow-Up" },
  { key: "other", label: "Other" },
];

const EMPTY_DOC_FORM = {
  full_name: "",
  specialization: "General Physician",
  qualification: "",
  consultation_fee: "1500",
  follow_up_fee: "800",
  room_number: "",
  available_days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
  start_time: "09:00",
  end_time: "17:00",
  slot_duration_minutes: "15",
  phone: "",
  is_active: true,
};

const EMPTY_SRV_FORM = {
  name: "",
  category: "consultation",
  price: "1500",
  duration_minutes: "15",
  is_active: true,
};

export default function ClinicDoctorsServices({ staff = false, defaultTab = "doctors" }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [tab, setTab] = useState(defaultTab);
  const [doctors, setDoctors] = useState([]);
  const [services, setServices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [docSearch, setDocSearch] = useState("");
  const [srvCategory, setSrvCategory] = useState("all");
  const [srvSearch, setSrvSearch] = useState("");

  // Doctor modal
  const [showDocModal, setShowDocModal] = useState(false);
  const [editingDocId, setEditingDocId] = useState(null);
  const [docForm, setDocForm] = useState(EMPTY_DOC_FORM);
  const [savingDoc, setSavingDoc] = useState(false);

  // Service modal
  const [showSrvModal, setShowSrvModal] = useState(false);
  const [editingSrvId, setEditingSrvId] = useState(null);
  const [srvForm, setSrvForm] = useState(EMPTY_SRV_FORM);
  const [savingSrv, setSavingSrv] = useState(false);

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [dRes, sRes] = await Promise.all([
        clinicApi.listDoctors(docSearch.trim() ? { search: docSearch.trim() } : {}),
        clinicApi.listServices({
          ...(srvCategory !== "all" ? { category: srvCategory } : {}),
          ...(srvSearch.trim() ? { search: srvSearch.trim() } : {}),
        }),
      ]);
      setDoctors(dRes.data?.results || []);
      setServices(sRes.data?.results || []);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load clinic doctors and services.");
    } finally {
      setLoading(false);
    }
  }, [docSearch, srvCategory, srvSearch]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openAddDoctor = () => {
    setEditingDocId(null);
    setDocForm(EMPTY_DOC_FORM);
    setShowDocModal(true);
  };

  const openEditDoctor = (d) => {
    setEditingDocId(d.id);
    setDocForm({
      full_name: d.full_name || "",
      specialization: d.specialization || "",
      qualification: d.qualification || "",
      consultation_fee: String(d.consultation_fee ?? "1500"),
      follow_up_fee: String(d.follow_up_fee ?? "800"),
      room_number: d.room_number || "",
      available_days: Array.isArray(d.available_days) ? d.available_days : [],
      start_time: d.start_time || "",
      end_time: d.end_time || "",
      slot_duration_minutes: String(d.slot_duration_minutes ?? "15"),
      phone: d.phone || "",
      is_active: Boolean(d.is_active),
    });
    setShowDocModal(true);
  };

  const toggleDay = (day) => {
    setDocForm((prev) => {
      const exists = prev.available_days.includes(day);
      return {
        ...prev,
        available_days: exists
          ? prev.available_days.filter((d) => d !== day)
          : [...prev.available_days, day],
      };
    });
  };

  const handleSaveDoctor = async (e) => {
    e.preventDefault();
    setSavingDoc(true);
    setError("");
    try {
      const payload = {
        ...docForm,
        consultation_fee: Number(docForm.consultation_fee || 0),
        follow_up_fee: Number(docForm.follow_up_fee || 0),
        slot_duration_minutes: Number(docForm.slot_duration_minutes || 15),
      };
      if (editingDocId) {
        await clinicApi.patchDoctor(editingDocId, payload);
      } else {
        await clinicApi.addDoctor(payload);
      }
      setShowDocModal(false);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not save doctor.");
    } finally {
      setSavingDoc(false);
    }
  };

  const toggleDoctorActive = async (d) => {
    try {
      await clinicApi.patchDoctor(d.id, { is_active: !d.is_active });
      await loadData();
    } catch {
      // ignore
    }
  };

  const deleteDoctor = async (d) => {
    if (!window.confirm(`Remove ${d.full_name}?`)) return;
    try {
      await clinicApi.removeDoctor(d.id);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not delete doctor.");
    }
  };

  const openAddService = () => {
    setEditingSrvId(null);
    setSrvForm(EMPTY_SRV_FORM);
    setShowSrvModal(true);
  };

  const openEditService = (s) => {
    setEditingSrvId(s.id);
    setSrvForm({
      name: s.name || "",
      category: s.category || "consultation",
      price: String(s.price ?? "0"),
      duration_minutes: String(s.duration_minutes ?? "15"),
      is_active: Boolean(s.is_active),
    });
    setShowSrvModal(true);
  };

  const handleSaveService = async (e) => {
    e.preventDefault();
    setSavingSrv(true);
    setError("");
    try {
      const payload = {
        ...srvForm,
        price: Number(srvForm.price || 0),
        duration_minutes: Number(srvForm.duration_minutes || 15),
      };
      if (editingSrvId) {
        await clinicApi.patchService(editingSrvId, payload);
      } else {
        await clinicApi.addService(payload);
      }
      setShowSrvModal(false);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not save service.");
    } finally {
      setSavingSrv(false);
    }
  };

  const toggleServiceActive = async (s) => {
    try {
      await clinicApi.patchService(s.id, { is_active: !s.is_active });
      await loadData();
    } catch {
      // ignore
    }
  };

  const deleteService = async (s) => {
    if (!window.confirm(`Delete service "${s.name}"?`)) return;
    try {
      await clinicApi.removeService(s.id);
      await loadData();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not delete service.");
    }
  };

  return (
    <Layout title="Doctors & Services">
      <div style={{ maxWidth: 1260, margin: "0 auto", padding: "8px 4px 36px" }}>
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
              Clinic Doctors &amp; Services Directory
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Manage outpatient doctors, consultation fees, schedules, and clinic procedures.
            </p>
          </div>
          <button
            type="button"
            onClick={tab === "doctors" ? openAddDoctor : openAddService}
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
            {tab === "doctors" ? "+ Add Doctor" : "+ Add Service"}
          </button>
        </div>

        {/* Main Tabs */}
        <div style={{ display: "flex", gap: 8, marginBottom: 18 }}>
          {[
            { key: "doctors", label: `Doctors & Schedules (${doctors.length})` },
            { key: "services", label: `Services & Procedures (${services.length})` },
          ].map((t) => {
            const active = tab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setTab(t.key)}
                style={{
                  padding: "8px 16px",
                  borderRadius: 999,
                  border: active ? `1px solid ${ACCENT}` : "1px solid #e5e7eb",
                  background: active ? "rgba(255,119,255,0.18)" : "#fff",
                  color: "#111827",
                  fontWeight: active ? 700 : 500,
                  fontSize: 13,
                  cursor: "pointer",
                }}
              >
                {t.label}
              </button>
            );
          })}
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

        {/* Doctors Tab */}
        {tab === "doctors" && (
          <>
            <div style={{ marginBottom: 14 }}>
              <input
                type="text"
                value={docSearch}
                onChange={(e) => setDocSearch(e.target.value)}
                placeholder="Search doctor name, specialization, room..."
                style={{
                  padding: "9px 14px",
                  borderRadius: 10,
                  border: "1px solid #d1d5db",
                  fontSize: 13,
                  minWidth: 280,
                  background: "#fff",
                }}
              />
            </div>

            {loading ? (
              <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>Loading doctors...</div>
            ) : doctors.length === 0 ? (
              <div style={emptyBoxStyle}>No doctors added yet. Click &ldquo;+ Add Doctor&rdquo; to begin.</div>
            ) : (
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))",
                  gap: 16,
                }}
              >
                {doctors.map((d) => (
                  <div
                    key={d.id}
                    style={{
                      background: "#fff",
                      border: "1px solid #e5e7eb",
                      borderRadius: 14,
                      padding: 18,
                      opacity: d.is_active ? 1 : 0.68,
                      display: "flex",
                      flexDirection: "column",
                      gap: 10,
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 16, color: "#111827" }}>{d.full_name}</div>
                        <div style={{ fontSize: 13, color: "#7c3aed", fontWeight: 600 }}>{d.specialization}</div>
                        {d.qualification && (
                          <div style={{ fontSize: 12, color: "#6b7280" }}>{d.qualification}</div>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => toggleDoctorActive(d)}
                        style={{
                          padding: "4px 10px",
                          borderRadius: 999,
                          border: "none",
                          fontSize: 11,
                          fontWeight: 700,
                          cursor: "pointer",
                          background: d.is_active ? "#dcfce7" : "#f3f4f6",
                          color: d.is_active ? "#166534" : "#6b7280",
                        }}
                      >
                        {d.is_active ? "Active" : "Inactive"}
                      </button>
                    </div>

                    <div
                      style={{
                        display: "grid",
                        gridTemplateColumns: "1fr 1fr 1fr",
                        gap: 8,
                        background: "#f9fafb",
                        borderRadius: 10,
                        padding: 10,
                        fontSize: 12,
                      }}
                    >
                      <div>
                        <div style={{ color: "#6b7280", fontSize: 11 }}>Consult Fee</div>
                        <strong>{formatMoney(d.consultation_fee)}</strong>
                      </div>
                      <div>
                        <div style={{ color: "#6b7280", fontSize: 11 }}>Follow-Up</div>
                        <strong>{formatMoney(d.follow_up_fee)}</strong>
                      </div>
                      <div>
                        <div style={{ color: "#6b7280", fontSize: 11 }}>Room</div>
                        <strong>{d.room_number || "—"}</strong>
                      </div>
                    </div>

                    <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                      {(d.available_days || []).map((day) => (
                        <span
                          key={day}
                          style={{
                            fontSize: 11,
                            fontWeight: 600,
                            padding: "2px 8px",
                            borderRadius: 6,
                            background: "rgba(255,119,255,0.14)",
                            color: "#111827",
                          }}
                        >
                          {day}
                        </span>
                      ))}
                    </div>

                    <div style={{ fontSize: 12, color: "#4b5563" }}>
                      Hours: {d.start_time || "—"} to {d.end_time || "—"} · Slot: {d.slot_duration_minutes}m
                    </div>

                    <div style={{ display: "flex", gap: 8, marginTop: "auto", paddingTop: 6 }}>
                      <button type="button" onClick={() => openEditDoctor(d)} style={smallBtn("#f3f4f6", "#111827")}>
                        Edit
                      </button>
                      <button type="button" onClick={() => deleteDoctor(d)} style={smallBtn("#fee2e2", "#991b1b")}>
                        Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}

        {/* Services Tab */}
        {tab === "services" && (
          <>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 10,
                marginBottom: 14,
              }}
            >
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {SERVICE_CATEGORIES.map((c) => {
                  const active = srvCategory === c.key;
                  return (
                    <button
                      key={c.key}
                      type="button"
                      onClick={() => setSrvCategory(c.key)}
                      style={{
                        padding: "6px 12px",
                        borderRadius: 999,
                        border: active ? `1px solid ${ACCENT}` : "1px solid #e5e7eb",
                        background: active ? "rgba(255,119,255,0.16)" : "#fff",
                        fontWeight: active ? 700 : 500,
                        fontSize: 12,
                        cursor: "pointer",
                      }}
                    >
                      {c.label}
                    </button>
                  );
                })}
              </div>
              <input
                type="text"
                value={srvSearch}
                onChange={(e) => setSrvSearch(e.target.value)}
                placeholder="Search service or procedure..."
                style={{
                  padding: "8px 12px",
                  borderRadius: 10,
                  border: "1px solid #d1d5db",
                  fontSize: 13,
                  minWidth: 220,
                  background: "#fff",
                }}
              />
            </div>

            <div
              style={{
                background: "#fff",
                border: "1px solid #e5e7eb",
                borderRadius: 14,
                overflow: "hidden",
              }}
            >
              {services.length === 0 ? (
                <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>
                  No clinic services found.
                </div>
              ) : (
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                  <thead>
                    <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                      <th style={{ padding: "12px 14px", color: "#4b5563" }}>Service / Procedure</th>
                      <th style={{ padding: "12px 14px", color: "#4b5563" }}>Category</th>
                      <th style={{ padding: "12px 14px", color: "#4b5563" }}>Price</th>
                      <th style={{ padding: "12px 14px", color: "#4b5563" }}>Duration</th>
                      <th style={{ padding: "12px 14px", color: "#4b5563" }}>Status</th>
                      <th style={{ padding: "12px 14px", color: "#4b5563", textAlign: "right" }}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {services.map((s) => (
                      <tr key={s.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                        <td style={{ padding: "12px 14px", fontWeight: 700, color: "#111827" }}>{s.name}</td>
                        <td style={{ padding: "12px 14px", color: "#4b5563" }}>{s.category_label}</td>
                        <td style={{ padding: "12px 14px", fontWeight: 700 }}>{formatMoney(s.price)}</td>
                        <td style={{ padding: "12px 14px", color: "#6b7280" }}>{s.duration_minutes} min</td>
                        <td style={{ padding: "12px 14px" }}>
                          <button
                            type="button"
                            onClick={() => toggleServiceActive(s)}
                            style={{
                              padding: "4px 10px",
                              borderRadius: 999,
                              border: "none",
                              fontSize: 11,
                              fontWeight: 700,
                              cursor: "pointer",
                              background: s.is_active ? "#dcfce7" : "#f3f4f6",
                              color: s.is_active ? "#166534" : "#6b7280",
                            }}
                          >
                            {s.is_active ? "Active" : "Inactive"}
                          </button>
                        </td>
                        <td style={{ padding: "12px 14px", textAlign: "right" }}>
                          <div style={{ display: "inline-flex", gap: 6 }}>
                            <button type="button" onClick={() => openEditService(s)} style={smallBtn("#f3f4f6", "#111827")}>
                              Edit
                            </button>
                            <button type="button" onClick={() => deleteService(s)} style={smallBtn("#fee2e2", "#991b1b")}>
                              Delete
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>

      {/* Add/Edit Doctor Modal */}
      {showDocModal && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 540 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>
                {editingDocId ? "Edit Doctor" : "Add Clinic Doctor"}
              </h2>
              <button type="button" onClick={() => setShowDocModal(false)} style={closeBtnStyle}>
                ✕
              </button>
            </div>
            <form onSubmit={handleSaveDoctor} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Full Name</label>
                  <input
                    required
                    value={docForm.full_name}
                    onChange={(e) => setDocForm((p) => ({ ...p, full_name: e.target.value }))}
                    placeholder="Dr. Ayesha Kamran"
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Specialization</label>
                  <input
                    value={docForm.specialization}
                    onChange={(e) => setDocForm((p) => ({ ...p, specialization: e.target.value }))}
                    placeholder="General Physician"
                    style={inputStyle}
                  />
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Qualification</label>
                  <input
                    value={docForm.qualification}
                    onChange={(e) => setDocForm((p) => ({ ...p, qualification: e.target.value }))}
                    placeholder="MBBS, FCPS"
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Room Number</label>
                  <input
                    value={docForm.room_number}
                    onChange={(e) => setDocForm((p) => ({ ...p, room_number: e.target.value }))}
                    placeholder="Room 101"
                    style={inputStyle}
                  />
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Consultation Fee ({currLabel})</label>
                  <input
                    type="number"
                    min="0"
                    value={docForm.consultation_fee}
                    onChange={(e) => setDocForm((p) => ({ ...p, consultation_fee: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Follow-Up Fee ({currLabel})</label>
                  <input
                    type="number"
                    min="0"
                    value={docForm.follow_up_fee}
                    onChange={(e) => setDocForm((p) => ({ ...p, follow_up_fee: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Slot (Minutes)</label>
                  <input
                    type="number"
                    min="5"
                    max="120"
                    value={docForm.slot_duration_minutes}
                    onChange={(e) => setDocForm((p) => ({ ...p, slot_duration_minutes: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Start Time</label>
                  <input
                    type="time"
                    value={docForm.start_time}
                    onChange={(e) => setDocForm((p) => ({ ...p, start_time: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>End Time</label>
                  <input
                    type="time"
                    value={docForm.end_time}
                    onChange={(e) => setDocForm((p) => ({ ...p, end_time: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Phone</label>
                  <input
                    value={docForm.phone}
                    onChange={(e) => setDocForm((p) => ({ ...p, phone: e.target.value }))}
                    placeholder="+92300..."
                    style={inputStyle}
                  />
                </div>
              </div>
              <div>
                <label style={labelStyle}>Available Days</label>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {ALL_DAYS.map((day) => {
                    const selected = docForm.available_days.includes(day);
                    return (
                      <button
                        key={day}
                        type="button"
                        onClick={() => toggleDay(day)}
                        style={{
                          padding: "5px 11px",
                          borderRadius: 8,
                          border: selected ? `1px solid ${ACCENT}` : "1px solid #d1d5db",
                          background: selected ? "rgba(255,119,255,0.22)" : "#fff",
                          fontWeight: selected ? 700 : 500,
                          fontSize: 12,
                          cursor: "pointer",
                        }}
                      >
                        {day}
                      </button>
                    );
                  })}
                </div>
              </div>
              <button type="submit" disabled={savingDoc} style={primaryBtnStyle}>
                {savingDoc ? "Saving..." : editingDocId ? "Save Changes" : "Add Doctor"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Add/Edit Service Modal */}
      {showSrvModal && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 440 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>
                {editingSrvId ? "Edit Service" : "Add Clinic Service"}
              </h2>
              <button type="button" onClick={() => setShowSrvModal(false)} style={closeBtnStyle}>
                ✕
              </button>
            </div>
            <form onSubmit={handleSaveService} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div>
                <label style={labelStyle}>Service / Procedure Name</label>
                <input
                  required
                  value={srvForm.name}
                  onChange={(e) => setSrvForm((p) => ({ ...p, name: e.target.value }))}
                  placeholder="ECG (12-Lead)"
                  style={inputStyle}
                />
              </div>
              <div>
                <label style={labelStyle}>Category</label>
                <select
                  value={srvForm.category}
                  onChange={(e) => setSrvForm((p) => ({ ...p, category: e.target.value }))}
                  style={inputStyle}
                >
                  {SERVICE_CATEGORIES.filter((c) => c.key !== "all").map((c) => (
                    <option key={c.key} value={c.key}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Price ({currLabel})</label>
                  <input
                    type="number"
                    min="0"
                    value={srvForm.price}
                    onChange={(e) => setSrvForm((p) => ({ ...p, price: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Duration (Minutes)</label>
                  <input
                    type="number"
                    min="5"
                    max="240"
                    value={srvForm.duration_minutes}
                    onChange={(e) => setSrvForm((p) => ({ ...p, duration_minutes: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
              </div>
              <button type="submit" disabled={savingSrv} style={primaryBtnStyle}>
                {savingSrv ? "Saving..." : editingSrvId ? "Save Changes" : "Add Service"}
              </button>
            </form>
          </div>
        </div>
      )}
    </Layout>
  );
}

const emptyBoxStyle = {
  background: "#fff",
  border: "1px solid #e5e7eb",
  borderRadius: 14,
  padding: 40,
  textAlign: "center",
  color: "#6b7280",
};

const smallBtn = (bg, color) => ({
  background: bg,
  color,
  border: "none",
  borderRadius: 8,
  padding: "6px 12px",
  fontSize: 12,
  fontWeight: 600,
  cursor: "pointer",
});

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

const primaryBtnStyle = {
  marginTop: 6,
  background: ACCENT,
  color: "#111827",
  border: "none",
  borderRadius: 10,
  padding: "10px 16px",
  fontWeight: 700,
  fontSize: 13,
  cursor: "pointer",
};
