import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { clinicApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const EMPTY_FORM = {
  full_name: "",
  phone: "",
  gender: "Female",
  age: "",
  blood_group: "",
  allergies: "",
  medical_history: "",
};

export default function ClinicPatients({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const basePrefix = staff ? "/staff/m" : "/owner/m";
  const navigate = useNavigate();

  const [patients, setPatients] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");

  // Add/Edit Modal
  const [showModal, setShowModal] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  // Patient 360 Drawer
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [drawerTab, setDrawerTab] = useState("appointments");

  const loadPatients = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = search.trim() ? { search: search.trim() } : {};
      const res = await clinicApi.listPatients(params);
      setPatients(res.data?.results || []);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load clinic patients.");
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    loadPatients();
  }, [loadPatients]);

  const openAdd = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setShowModal(true);
  };

  const openEdit = (p) => {
    setEditingId(p.id);
    setForm({
      full_name: p.full_name || "",
      phone: p.phone || "",
      gender: p.gender || "",
      age: p.age !== null && p.age !== undefined ? String(p.age) : "",
      blood_group: p.blood_group || "",
      allergies: p.allergies || "",
      medical_history: p.medical_history || "",
    });
    setShowModal(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      const payload = {
        ...form,
        age: form.age === "" ? null : Number(form.age),
      };
      if (editingId) {
        await clinicApi.patchPatient(editingId, payload);
      } else {
        await clinicApi.addPatient(payload);
      }
      setShowModal(false);
      await loadPatients();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not save patient.");
    } finally {
      setSaving(false);
    }
  };

  const open360 = async (id) => {
    setSelectedId(id);
    setDrawerTab("appointments");
    setLoadingDetail(true);
    try {
      const res = await clinicApi.getPatient360(id);
      setDetail(res.data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load Patient 360 profile.");
    } finally {
      setLoadingDetail(false);
    }
  };

  return (
    <Layout title="Clinic Patients EMR">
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
              Clinic Patients Directory (360° EMR)
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Auto-registered from appointments with full OPD visit history, prescriptions, and billing ledger.
            </p>
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name, CLN code, phone..."
              style={{
                padding: "8px 14px",
                borderRadius: 10,
                border: "1px solid #d1d5db",
                fontSize: 13,
                minWidth: 230,
                background: "#fff",
              }}
            />
            <button
              type="button"
              onClick={openAdd}
              style={{
                background: ACCENT,
                color: "#111827",
                border: "none",
                borderRadius: 10,
                padding: "9px 16px",
                fontWeight: 700,
                fontSize: 13,
                cursor: "pointer",
              }}
            >
              + Add Patient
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

        {/* Table */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e5e7eb",
            borderRadius: 14,
            overflow: "hidden",
          }}
        >
          {loading ? (
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>Loading patients...</div>
          ) : patients.length === 0 ? (
            <div style={{ padding: 44, textAlign: "center", color: "#6b7280" }}>
              No clinic patients found. Booking an appointment automatically creates a patient record.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Patient Code</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Patient</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Age / Gender</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Allergies &amp; History</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Visits / Billing</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563", textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {patients.map((p) => (
                    <tr key={p.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "12px 14px" }}>
                        <span
                          style={{
                            background: "rgba(255,119,255,0.18)",
                            color: "#5b21b6",
                            padding: "4px 9px",
                            borderRadius: 7,
                            fontWeight: 700,
                            fontSize: 12,
                          }}
                        >
                          {p.patient_code}
                        </span>
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 700, color: "#111827" }}>{p.full_name}</div>
                        <div style={{ fontSize: 12, color: "#6b7280" }}>{p.phone}</div>
                      </td>
                      <td style={{ padding: "12px 14px", color: "#374151" }}>
                        {p.age ? `${p.age}y` : "—"} · {p.gender || "—"}
                        {p.blood_group ? ` · ${p.blood_group}` : ""}
                      </td>
                      <td style={{ padding: "12px 14px", maxWidth: 260 }}>
                        {p.allergies && (
                          <span
                            style={{
                              display: "inline-block",
                              background: "#fef3c7",
                              color: "#92400e",
                              fontSize: 11,
                              fontWeight: 600,
                              padding: "2px 8px",
                              borderRadius: 999,
                              marginRight: 6,
                            }}
                          >
                            Allergy: {p.allergies}
                          </span>
                        )}
                        {p.medical_history && (
                          <span style={{ fontSize: 12, color: "#4b5563" }}>{p.medical_history}</span>
                        )}
                        {!p.allergies && !p.medical_history && (
                          <span style={{ color: "#9ca3af", fontSize: 12 }}>None recorded</span>
                        )}
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 700 }}>
                          {p.visits_count} visits · {formatMoney(p.total_billed)}
                        </div>
                        {Number(p.pending_balance || 0) > 0 && (
                          <div style={{ fontSize: 11, fontWeight: 700, color: "#dc2626" }}>
                            Due: {formatMoney(p.pending_balance)}
                          </div>
                        )}
                      </td>
                      <td style={{ padding: "12px 14px", textAlign: "right" }}>
                        <div style={{ display: "inline-flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                          <button type="button" onClick={() => open360(p.id)} style={miniBtn("rgba(255,119,255,0.2)", "#111827")}>
                            360° EMR
                          </button>
                          <button
                            type="button"
                            onClick={() => navigate(`${basePrefix}/prescriptions?patient_id=${p.id}`)}
                            style={miniBtn("#ede9fe", "#5b21b6")}
                          >
                            Write Rx
                          </button>
                          <button
                            type="button"
                            onClick={() => navigate(`${basePrefix}/billing?patient_id=${p.id}`)}
                            style={miniBtn("#ecfdf5", "#047857")}
                          >
                            Bill
                          </button>
                          <button type="button" onClick={() => openEdit(p)} style={miniBtn("#f3f4f6", "#111827")}>
                            Edit
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Patient 360° Slide-Over Drawer */}
      {selectedId && (
        <div
          onClick={() => setSelectedId(null)}
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(17,24,39,0.45)",
            display: "flex",
            justifyContent: "flex-end",
            zIndex: 1000,
          }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              background: "#fff",
              width: "100%",
              maxWidth: 600,
              height: "100%",
              overflowY: "auto",
              padding: 24,
              boxShadow: "-10px 0 40px rgba(0,0,0,0.18)",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>Patient 360° EMR</h2>
              <button
                type="button"
                onClick={() => setSelectedId(null)}
                style={{ background: "#f3f4f6", border: "none", borderRadius: 8, width: 30, height: 30, cursor: "pointer" }}
              >
                ✕
              </button>
            </div>

            {loadingDetail || !detail ? (
              <div style={{ padding: 30, textAlign: "center", color: "#6b7280" }}>Loading Patient 360°...</div>
            ) : (
              <>
                <div
                  style={{
                    background: "#f9fafb",
                    border: "1px solid #e5e7eb",
                    borderRadius: 12,
                    padding: 14,
                    marginBottom: 14,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <div>
                      <span style={{ fontSize: 11, fontWeight: 700, color: "#6d28d9" }}>{detail.patient_code}</span>
                      <div style={{ fontSize: 17, fontWeight: 800, color: "#111827" }}>{detail.full_name}</div>
                      <div style={{ fontSize: 12, color: "#4b5563" }}>
                        {detail.phone} · {detail.age ? `${detail.age}y` : "—"} · {detail.gender || "—"}
                        {detail.blood_group ? ` · Blood: ${detail.blood_group}` : ""}
                      </div>
                    </div>
                    <div style={{ textAlign: "right", fontSize: 12 }}>
                      <div>Billed: <strong>{formatMoney(detail.total_billed)}</strong></div>
                      <div style={{ color: Number(detail.pending_balance || 0) > 0 ? "#dc2626" : "#047857", fontWeight: 700 }}>
                        Due: {formatMoney(detail.pending_balance)}
                      </div>
                    </div>
                  </div>
                  {(detail.allergies || detail.medical_history) && (
                    <div style={{ marginTop: 8, fontSize: 12, color: "#374151" }}>
                      {detail.allergies && <div><strong>Allergies:</strong> {detail.allergies}</div>}
                      {detail.medical_history && <div><strong>History:</strong> {detail.medical_history}</div>}
                    </div>
                  )}
                </div>

                {/* Quick Drawer Actions */}
                <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                  <button
                    type="button"
                    onClick={() => navigate(`${basePrefix}/prescriptions?patient_id=${detail.id}`)}
                    style={{ ...miniBtn(ACCENT, "#111827"), padding: "7px 14px", fontSize: 12 }}
                  >
                    + Write Prescription
                  </button>
                  <button
                    type="button"
                    onClick={() => navigate(`${basePrefix}/billing?patient_id=${detail.id}`)}
                    style={{ ...miniBtn("#dcfce7", "#166534"), padding: "7px 14px", fontSize: 12 }}
                  >
                    + Create Invoice
                  </button>
                </div>

                {/* Drawer Tabs */}
                <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                  {[
                    { key: "appointments", label: `OPD Visits (${(detail.appointments || []).length})` },
                    { key: "prescriptions", label: `Prescriptions (${(detail.prescriptions || []).length})` },
                    { key: "invoices", label: `Billing (${(detail.invoices || []).length})` },
                  ].map((t) => {
                    const active = drawerTab === t.key;
                    return (
                      <button
                        key={t.key}
                        type="button"
                        onClick={() => setDrawerTab(t.key)}
                        style={{
                          padding: "7px 12px",
                          borderRadius: 999,
                          border: active ? `1px solid ${ACCENT}` : "1px solid #e5e7eb",
                          background: active ? "rgba(255,119,255,0.16)" : "#fff",
                          fontWeight: active ? 700 : 500,
                          fontSize: 12,
                          cursor: "pointer",
                        }}
                      >
                        {t.label}
                      </button>
                    );
                  })}
                </div>

                {drawerTab === "appointments" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    {(detail.appointments || []).length === 0 ? (
                      <div style={{ color: "#6b7280", fontSize: 13 }}>No OPD visits recorded.</div>
                    ) : (
                      detail.appointments.map((a) => (
                        <div key={a.id} style={drawerCardStyle}>
                          <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                            <span>Token #{a.token_number} · {a.doctor_name}</span>
                            <span>{a.appointment_date}</span>
                          </div>
                          <div style={{ fontSize: 12, color: "#6b7280", marginTop: 3 }}>
                            {a.visit_type_label} {a.service_name ? `· ${a.service_name}` : ""} · {a.status_label} · {formatMoney(a.fee)}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                )}

                {drawerTab === "prescriptions" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    {(detail.prescriptions || []).length === 0 ? (
                      <div style={{ color: "#6b7280", fontSize: 13 }}>No prescriptions recorded yet.</div>
                    ) : (
                      detail.prescriptions.map((rx) => (
                        <div key={rx.id} style={drawerCardStyle}>
                          <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                            <span>{rx.rx_number} · {rx.doctor_name || "Doctor"}</span>
                            <span style={{ fontSize: 11, color: "#6b7280" }}>
                              {rx.created_at ? rx.created_at.slice(0, 10) : ""}
                            </span>
                          </div>
                          {rx.diagnosis && (
                            <div style={{ fontSize: 12, color: "#111827", marginTop: 4 }}>
                              <strong>Dx:</strong> {rx.diagnosis}
                            </div>
                          )}
                          {rx.vitals?.temp && (
                            <div style={{ fontSize: 11, color: "#4b5563", marginTop: 2 }}>
                              Temp: {rx.vitals.temp} °{rx.vitals.temp_unit || "F"}
                              {rx.vitals.bp ? ` · BP: ${rx.vitals.bp}` : ""}
                              {rx.vitals.spo2 ? ` · SpO2: ${rx.vitals.spo2}%` : ""}
                            </div>
                          )}
                          <div style={{ fontSize: 12, color: "#6b7280", marginTop: 4 }}>
                            {(rx.medications || []).map((m) => `${m.name} (${m.frequency})`).join(", ") || "No medications"}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                )}

                {drawerTab === "invoices" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    {(detail.invoices || []).length === 0 ? (
                      <div style={{ color: "#6b7280", fontSize: 13 }}>No invoices generated yet.</div>
                    ) : (
                      detail.invoices.map((inv) => (
                        <div key={inv.id} style={drawerCardStyle}>
                          <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                            <span>{inv.invoice_number}</span>
                            <span>{formatMoney(inv.total_amount)}</span>
                          </div>
                          <div style={{ fontSize: 12, color: "#6b7280", marginTop: 3 }}>
                            Status: <strong>{inv.payment_status_label}</strong> · Paid: {formatMoney(inv.amount_paid)} · Balance: {formatMoney(inv.balance_due)}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {/* Add/Edit Patient Modal */}
      {showModal && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(17,24,39,0.45)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1000,
            padding: 16,
          }}
        >
          <div style={{ background: "#fff", borderRadius: 16, padding: 22, width: "100%", maxWidth: 480 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>
                {editingId ? "Edit Patient" : "Add Clinic Patient"}
              </h2>
              <button
                type="button"
                onClick={() => setShowModal(false)}
                style={{ background: "#f3f4f6", border: "none", borderRadius: 8, width: 28, height: 28, cursor: "pointer" }}
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleSave} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <input
                required
                placeholder="Full Name"
                value={form.full_name}
                onChange={(e) => setForm((p) => ({ ...p, full_name: e.target.value }))}
                style={inputStyle}
              />
              <input
                required
                placeholder="Phone (+92300...)"
                value={form.phone}
                onChange={(e) => setForm((p) => ({ ...p, phone: e.target.value }))}
                style={inputStyle}
              />
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8 }}>
                <select
                  value={form.gender}
                  onChange={(e) => setForm((p) => ({ ...p, gender: e.target.value }))}
                  style={inputStyle}
                >
                  <option value="Female">Female</option>
                  <option value="Male">Male</option>
                  <option value="Other">Other</option>
                </select>
                <input
                  type="number"
                  min="0"
                  placeholder="Age"
                  value={form.age}
                  onChange={(e) => setForm((p) => ({ ...p, age: e.target.value }))}
                  style={inputStyle}
                />
                <input
                  placeholder="Blood (O+)"
                  value={form.blood_group}
                  onChange={(e) => setForm((p) => ({ ...p, blood_group: e.target.value }))}
                  style={inputStyle}
                />
              </div>
              <input
                placeholder="Allergies (optional)"
                value={form.allergies}
                onChange={(e) => setForm((p) => ({ ...p, allergies: e.target.value }))}
                style={inputStyle}
              />
              <textarea
                rows={2}
                placeholder="Medical history / chronic notes"
                value={form.medical_history}
                onChange={(e) => setForm((p) => ({ ...p, medical_history: e.target.value }))}
                style={inputStyle}
              />
              <button
                type="submit"
                disabled={saving}
                style={{
                  marginTop: 6,
                  background: ACCENT,
                  color: "#111827",
                  border: "none",
                  borderRadius: 10,
                  padding: "10px 16px",
                  fontWeight: 700,
                  cursor: "pointer",
                }}
              >
                {saving ? "Saving..." : "Save Patient"}
              </button>
            </form>
          </div>
        </div>
      )}
    </Layout>
  );
}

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

const drawerCardStyle = {
  border: "1px solid #e5e7eb",
  borderRadius: 10,
  padding: 12,
  fontSize: 13,
};

const inputStyle = {
  width: "100%",
  padding: "9px 11px",
  borderRadius: 8,
  border: "1px solid #d1d5db",
  fontSize: 13,
  boxSizing: "border-box",
};
