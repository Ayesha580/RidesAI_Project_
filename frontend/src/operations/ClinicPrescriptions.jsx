import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { clinicApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const EMPTY_MED = { name: "", dosage: "", frequency: "", duration: "", instructions: "" };

const EMPTY_RX = {
  patient_id: "",
  doctor_id: "",
  appointment_id: "",
  chief_complaint: "",
  diagnosis: "",
  bp: "",
  pulse: "",
  temp: "",
  temp_unit: "F",
  weight: "",
  spo2: "",
  medications: [{ ...EMPTY_MED }],
  advice: "",
  follow_up_date: "",
};

export default function ClinicPrescriptions({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const [searchParams, setSearchParams] = useSearchParams();

  const [prescriptions, setPrescriptions] = useState([]);
  const [patients, setPatients] = useState([]);
  const [doctors, setDoctors] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [doctorFilter, setDoctorFilter] = useState("all");
  const [error, setError] = useState("");

  // Write Rx Modal
  const [showModal, setShowModal] = useState(false);
  const [form, setForm] = useState(EMPTY_RX);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");

  // Printable Sheet Modal
  const [printRx, setPrintRx] = useState(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const rxParams = {};
      if (doctorFilter !== "all") rxParams.doctor_id = doctorFilter;
      if (search.trim()) rxParams.search = search.trim();
      const [rxRes, patRes, docRes] = await Promise.all([
        clinicApi.listPrescriptions(rxParams),
        clinicApi.listPatients({}),
        clinicApi.listDoctors({}),
      ]);
      setPrescriptions(rxRes.data?.results || []);
      setPatients(patRes.data?.results || []);
      setDoctors(docRes.data?.results || []);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load clinic prescriptions.");
    } finally {
      setLoading(false);
    }
  }, [doctorFilter, search]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Auto-open Write Rx modal when launched via ?patient_id=&doctor_id=&appointment_id=
  useEffect(() => {
    const pid = searchParams.get("patient_id") || "";
    const did = searchParams.get("doctor_id") || "";
    const aid = searchParams.get("appointment_id") || "";
    if (pid || aid) {
      setForm({
        ...EMPTY_RX,
        patient_id: pid,
        doctor_id: did,
        appointment_id: aid,
        medications: [{ ...EMPTY_MED }],
      });
      setFormError("");
      setShowModal(true);
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const openWriteModal = () => {
    setForm({
      ...EMPTY_RX,
      patient_id: patients[0] ? String(patients[0].id) : "",
      doctor_id: doctors[0] ? String(doctors[0].id) : "",
      medications: [{ ...EMPTY_MED }],
    });
    setFormError("");
    setShowModal(true);
  };

  const updateMed = (idx, field, val) => {
    setForm((prev) => ({
      ...prev,
      medications: prev.medications.map((m, i) => (i === idx ? { ...m, [field]: val } : m)),
    }));
  };

  const addMedRow = () => {
    setForm((prev) => ({ ...prev, medications: [...prev.medications, { ...EMPTY_MED }] }));
  };

  const removeMedRow = (idx) => {
    setForm((prev) => ({
      ...prev,
      medications: prev.medications.filter((_, i) => i !== idx),
    }));
  };

  const handleSaveRx = async (e) => {
    e.preventDefault();
    setFormError("");
    if (!form.patient_id) {
      setFormError("Please select a patient.");
      return;
    }
    if (form.temp !== "") {
      const tVal = Number(form.temp);
      if (Number.isNaN(tVal)) {
        setFormError("Temperature must be a numeric value.");
        return;
      }
      if (form.temp_unit === "C" && (tVal < 30 || tVal > 45)) {
        setFormError("Celsius temperature should be between 30 °C and 45 °C.");
        return;
      }
      if (form.temp_unit === "F" && (tVal < 85 || tVal > 113)) {
        setFormError("Fahrenheit temperature should be between 85 °F and 113 °F.");
        return;
      }
    }

    setSaving(true);
    try {
      const res = await clinicApi.addPrescription({
        patient_id: Number(form.patient_id),
        doctor_id: form.doctor_id ? Number(form.doctor_id) : null,
        appointment_id: form.appointment_id ? Number(form.appointment_id) : null,
        chief_complaint: form.chief_complaint,
        diagnosis: form.diagnosis,
        vitals: {
          bp: form.bp,
          pulse: form.pulse,
          temp: form.temp,
          temp_unit: form.temp_unit,
          weight: form.weight,
          spo2: form.spo2,
        },
        medications: form.medications.filter((m) => m.name.trim()),
        advice: form.advice,
        follow_up_date: form.follow_up_date || null,
      });
      setShowModal(false);
      setPrintRx(res.data);
      await loadAll();
    } catch (err) {
      setFormError(err?.response?.data?.detail || "Could not save prescription.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Layout title="Clinic Prescriptions (EMR)">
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
              Clinic Digital Prescriptions &amp; Visit Notes
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Structured vitals (°F / °C), clinical notes, medication builder, and 1-click printable Rx sheets.
            </p>
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <select
              value={doctorFilter}
              onChange={(e) => setDoctorFilter(e.target.value)}
              style={{ padding: "8px 12px", borderRadius: 10, border: "1px solid #d1d5db", fontSize: 13, background: "#fff" }}
            >
              <option value="all">All Doctors</option>
              {doctors.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search CRX #, patient, diagnosis..."
              style={{
                padding: "8px 13px",
                borderRadius: 10,
                border: "1px solid #d1d5db",
                fontSize: 13,
                minWidth: 220,
                background: "#fff",
              }}
            />
            <button
              type="button"
              onClick={openWriteModal}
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
              + Write Prescription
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
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>Loading prescriptions...</div>
          ) : prescriptions.length === 0 ? (
            <div style={{ padding: 44, textAlign: "center", color: "#6b7280" }}>
              No prescriptions written yet. Click &ldquo;+ Write Prescription&rdquo; to create one.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Rx #</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Patient</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Doctor</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Diagnosis &amp; Vitals</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Medications</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563", textAlign: "right" }}>Sheet</th>
                  </tr>
                </thead>
                <tbody>
                  {prescriptions.map((rx) => (
                    <tr key={rx.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "12px 14px", fontWeight: 700, color: "#111827" }}>
                        <div>{rx.rx_number}</div>
                        <div style={{ fontSize: 11, fontWeight: 400, color: "#6b7280" }}>
                          {rx.created_at ? rx.created_at.slice(0, 10) : ""}
                        </div>
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 700 }}>{rx.patient_name}</div>
                        <div style={{ fontSize: 12, color: "#6b7280" }}>{rx.patient_code}</div>
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 600 }}>{rx.doctor_name || "—"}</div>
                        <div style={{ fontSize: 12, color: "#6b7280" }}>{rx.doctor_specialization}</div>
                      </td>
                      <td style={{ padding: "12px 14px", maxWidth: 280 }}>
                        <div style={{ fontWeight: 600, color: "#111827" }}>{rx.diagnosis || rx.chief_complaint || "—"}</div>
                        <div style={{ fontSize: 11, color: "#6b7280", marginTop: 2 }}>
                          {rx.vitals?.temp ? `Temp: ${rx.vitals.temp} °${rx.vitals.temp_unit || "F"}` : ""}
                          {rx.vitals?.bp ? ` · BP: ${rx.vitals.bp}` : ""}
                          {rx.vitals?.spo2 ? ` · SpO2: ${rx.vitals.spo2}%` : ""}
                        </div>
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <strong>{(rx.medications || []).length}</strong> item(s)
                        <div style={{ fontSize: 11, color: "#6b7280" }}>
                          {(rx.medications || []).slice(0, 2).map((m) => m.name).join(", ")}
                        </div>
                      </td>
                      <td style={{ padding: "12px 14px", textAlign: "right" }}>
                        <button
                          type="button"
                          onClick={() => setPrintRx(rx)}
                          style={{
                            background: "rgba(255,119,255,0.2)",
                            color: "#111827",
                            border: `1px solid ${ACCENT}`,
                            borderRadius: 8,
                            padding: "6px 12px",
                            fontSize: 12,
                            fontWeight: 700,
                            cursor: "pointer",
                          }}
                        >
                          Print Rx
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Write Prescription Modal */}
      {showModal && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 760 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 18, fontWeight: 700 }}>Write Digital Prescription</h2>
              <button type="button" onClick={() => setShowModal(false)} style={closeBtnStyle}>
                ✕
              </button>
            </div>

            {formError && (
              <div
                style={{
                  background: "#fef2f2",
                  border: "1px solid #fecaca",
                  color: "#991b1b",
                  padding: "8px 12px",
                  borderRadius: 8,
                  marginBottom: 12,
                  fontSize: 13,
                }}
              >
                {formError}
              </div>
            )}

            <form onSubmit={handleSaveRx} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Patient</label>
                  <select
                    required
                    value={form.patient_id}
                    onChange={(e) => setForm((p) => ({ ...p, patient_id: e.target.value }))}
                    style={inputStyle}
                  >
                    <option value="">Select Patient...</option>
                    {patients.map((pt) => (
                      <option key={pt.id} value={pt.id}>
                        {pt.full_name} ({pt.patient_code})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label style={labelStyle}>Doctor</label>
                  <select
                    value={form.doctor_id}
                    onChange={(e) => setForm((p) => ({ ...p, doctor_id: e.target.value }))}
                    style={inputStyle}
                  >
                    <option value="">Select Doctor...</option>
                    {doctors.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.full_name} ({d.specialization})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Chief Complaint</label>
                  <input
                    value={form.chief_complaint}
                    onChange={(e) => setForm((p) => ({ ...p, chief_complaint: e.target.value }))}
                    placeholder="Fever, cough since 2 days..."
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Clinical Diagnosis</label>
                  <input
                    value={form.diagnosis}
                    onChange={(e) => setForm((p) => ({ ...p, diagnosis: e.target.value }))}
                    placeholder="Upper Respiratory Tract Infection"
                    style={inputStyle}
                  />
                </div>
              </div>

              {/* Vitals with C / F Toggle */}
              <div style={{ background: "#f9fafb", border: "1px solid #e5e7eb", borderRadius: 10, padding: 12 }}>
                <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 8 }}>Patient Vitals</div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))", gap: 8 }}>
                  <div>
                    <label style={labelStyle}>BP (mmHg)</label>
                    <input
                      value={form.bp}
                      onChange={(e) => setForm((p) => ({ ...p, bp: e.target.value }))}
                      placeholder="120/80"
                      style={inputStyle}
                    />
                  </div>
                  <div>
                    <label style={labelStyle}>Pulse (/min)</label>
                    <input
                      value={form.pulse}
                      onChange={(e) => setForm((p) => ({ ...p, pulse: e.target.value }))}
                      placeholder="76"
                      style={inputStyle}
                    />
                  </div>
                  <div>
                    <label style={labelStyle}>Temperature</label>
                    <div style={{ display: "flex", gap: 4 }}>
                      <input
                        value={form.temp}
                        onChange={(e) => setForm((p) => ({ ...p, temp: e.target.value }))}
                        placeholder={form.temp_unit === "C" ? "37.0" : "98.6"}
                        style={inputStyle}
                      />
                      <select
                        aria-label="Temperature Unit"
                        value={form.temp_unit}
                        onChange={(e) => setForm((p) => ({ ...p, temp_unit: e.target.value }))}
                        style={{ ...inputStyle, width: 64, fontWeight: 700 }}
                      >
                        <option value="F">°F</option>
                        <option value="C">°C</option>
                      </select>
                    </div>
                  </div>
                  <div>
                    <label style={labelStyle}>Weight (kg)</label>
                    <input
                      value={form.weight}
                      onChange={(e) => setForm((p) => ({ ...p, weight: e.target.value }))}
                      placeholder="70"
                      style={inputStyle}
                    />
                  </div>
                  <div>
                    <label style={labelStyle}>SpO2 (%)</label>
                    <input
                      value={form.spo2}
                      onChange={(e) => setForm((p) => ({ ...p, spo2: e.target.value }))}
                      placeholder="98"
                      style={inputStyle}
                    />
                  </div>
                </div>
              </div>

              {/* Medications Builder */}
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                  <label style={{ ...labelStyle, marginBottom: 0 }}>Rx Medications</label>
                  <button
                    type="button"
                    onClick={addMedRow}
                    style={{
                      background: "rgba(255,119,255,0.2)",
                      color: "#111827",
                      border: `1px solid ${ACCENT}`,
                      borderRadius: 7,
                      padding: "4px 10px",
                      fontSize: 11,
                      fontWeight: 700,
                      cursor: "pointer",
                    }}
                  >
                    + Add Medicine
                  </button>
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {form.medications.map((m, idx) => (
                    <div
                      key={idx}
                      style={{ display: "grid", gridTemplateColumns: "1.4fr 0.8fr 0.9fr 0.8fr 1.2fr auto", gap: 6 }}
                    >
                      <input
                        placeholder="Medicine (e.g. Panadol)"
                        value={m.name}
                        onChange={(e) => updateMed(idx, "name", e.target.value)}
                        style={inputStyle}
                      />
                      <input
                        placeholder="Dosage (500mg)"
                        value={m.dosage}
                        onChange={(e) => updateMed(idx, "dosage", e.target.value)}
                        style={inputStyle}
                      />
                      <input
                        placeholder="Freq (1+0+1)"
                        value={m.frequency}
                        onChange={(e) => updateMed(idx, "frequency", e.target.value)}
                        style={inputStyle}
                      />
                      <input
                        placeholder="Days (5 days)"
                        value={m.duration}
                        onChange={(e) => updateMed(idx, "duration", e.target.value)}
                        style={inputStyle}
                      />
                      <input
                        placeholder="After meal"
                        value={m.instructions}
                        onChange={(e) => updateMed(idx, "instructions", e.target.value)}
                        style={inputStyle}
                      />
                      {form.medications.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeMedRow(idx)}
                          style={{
                            background: "#fee2e2",
                            color: "#991b1b",
                            border: "none",
                            borderRadius: 8,
                            padding: "0 10px",
                            cursor: "pointer",
                            fontWeight: 700,
                          }}
                        >
                          ✕
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 10 }}>
                <div>
                  <label style={labelStyle}>Clinical Advice</label>
                  <input
                    value={form.advice}
                    onChange={(e) => setForm((p) => ({ ...p, advice: e.target.value }))}
                    placeholder="Rest, hydration, avoid cold drinks..."
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Follow-Up Date</label>
                  <input
                    type="date"
                    value={form.follow_up_date}
                    onChange={(e) => setForm((p) => ({ ...p, follow_up_date: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={saving}
                style={{
                  marginTop: 4,
                  background: ACCENT,
                  color: "#111827",
                  border: "none",
                  borderRadius: 10,
                  padding: "10px 16px",
                  fontWeight: 700,
                  fontSize: 13,
                  cursor: "pointer",
                }}
              >
                {saving ? "Saving..." : "Save & Preview Printable Rx"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Printable Rx Sheet Modal */}
      {printRx && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 680 }}>
            <div className="no-print" style={{ display: "flex", justifyContent: "space-between", marginBottom: 12 }}>
              <span style={{ fontWeight: 700 }}>Printable Prescription Sheet</span>
              <button type="button" onClick={() => setPrintRx(null)} style={closeBtnStyle}>
                ✕
              </button>
            </div>
            <div style={{ border: "1px solid #d1d5db", borderRadius: 12, padding: 22 }}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  borderBottom: "2px solid #111827",
                  paddingBottom: 12,
                  marginBottom: 14,
                }}
              >
                <div>
                  <div style={{ fontSize: 19, fontWeight: 800 }}>
                    {printRx.clinic?.name || "CareFirst Polyclinic"}
                  </div>
                  {printRx.clinic?.address && (
                    <div style={{ fontSize: 12, color: "#4b5563" }}>{printRx.clinic.address}</div>
                  )}
                  {printRx.clinic?.phone && (
                    <div style={{ fontSize: 12, color: "#4b5563" }}>{printRx.clinic.phone}</div>
                  )}
                </div>
                <div style={{ textAlign: "right" }}>
                  <div style={{ fontWeight: 700, fontSize: 14 }}>{printRx.doctor_name || "Attending Physician"}</div>
                  <div style={{ fontSize: 12, color: "#4b5563" }}>{printRx.doctor_specialization}</div>
                  <div style={{ fontSize: 11, color: "#6b7280" }}>{printRx.doctor_qualification}</div>
                </div>
              </div>

              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  background: "#f9fafb",
                  borderRadius: 8,
                  padding: "10px 12px",
                  fontSize: 12,
                  marginBottom: 14,
                }}
              >
                <div>
                  <div>
                    <strong>Patient:</strong> {printRx.patient_name} ({printRx.patient_code})
                  </div>
                  <div>
                    <strong>Age / Gender:</strong> {printRx.patient_age || "—"}y / {printRx.patient_gender || "—"}
                  </div>
                </div>
                <div style={{ textAlign: "right" }}>
                  <div><strong>Rx #:</strong> {printRx.rx_number}</div>
                  <div><strong>Date:</strong> {printRx.created_at ? printRx.created_at.slice(0, 10) : "—"}</div>
                </div>
              </div>

              {/* Vitals Strip */}
              <div
                style={{
                  display: "flex",
                  gap: 14,
                  flexWrap: "wrap",
                  fontSize: 12,
                  padding: "8px 0",
                  borderBottom: "1px solid #e5e7eb",
                  marginBottom: 12,
                }}
              >
                {printRx.vitals?.bp && <span><strong>BP:</strong> {printRx.vitals.bp}</span>}
                {printRx.vitals?.pulse && <span><strong>Pulse:</strong> {printRx.vitals.pulse} /min</span>}
                {printRx.vitals?.temp && (
                  <span>
                    <strong>Temp:</strong> {printRx.vitals.temp} °{printRx.vitals.temp_unit || "F"}
                  </span>
                )}
                {printRx.vitals?.weight && <span><strong>Weight:</strong> {printRx.vitals.weight} kg</span>}
                {printRx.vitals?.spo2 && <span><strong>SpO2:</strong> {printRx.vitals.spo2}%</span>}
              </div>

              {printRx.chief_complaint && (
                <div style={{ fontSize: 13, marginBottom: 6 }}>
                  <strong>Chief Complaint:</strong> {printRx.chief_complaint}
                </div>
              )}
              {printRx.diagnosis && (
                <div style={{ fontSize: 13, marginBottom: 14 }}>
                  <strong>Diagnosis:</strong> {printRx.diagnosis}
                </div>
              )}

              <div style={{ fontSize: 16, fontWeight: 800, marginBottom: 8 }}>℞ Medications</div>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12, marginBottom: 14 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #d1d5db", textAlign: "left" }}>
                    <th style={{ padding: "6px 4px" }}>Medicine</th>
                    <th style={{ padding: "6px 4px" }}>Dosage</th>
                    <th style={{ padding: "6px 4px" }}>Frequency</th>
                    <th style={{ padding: "6px 4px" }}>Duration</th>
                    <th style={{ padding: "6px 4px" }}>Instructions</th>
                  </tr>
                </thead>
                <tbody>
                  {(printRx.medications || []).map((m, i) => (
                    <tr key={i} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "6px 4px", fontWeight: 700 }}>{m.name}</td>
                      <td style={{ padding: "6px 4px" }}>{m.dosage || "—"}</td>
                      <td style={{ padding: "6px 4px" }}>{m.frequency || "—"}</td>
                      <td style={{ padding: "6px 4px" }}>{m.duration || "—"}</td>
                      <td style={{ padding: "6px 4px" }}>{m.instructions || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {printRx.advice && (
                <div style={{ fontSize: 12, marginBottom: 8 }}>
                  <strong>Advice:</strong> {printRx.advice}
                </div>
              )}
              {printRx.follow_up_date && (
                <div style={{ fontSize: 12, marginBottom: 18 }}>
                  <strong>Follow-Up Date:</strong> {printRx.follow_up_date}
                </div>
              )}
              <div style={{ display: "flex", justifyContent: "flex-end", paddingTop: 18 }}>
                <div style={{ borderTop: "1px solid #6b7280", paddingTop: 4, fontSize: 12, minWidth: 180, textAlign: "center" }}>
                  Doctor Signature
                </div>
              </div>
            </div>

            <div className="no-print" style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 14 }}>
              <button
                type="button"
                onClick={() => window.print()}
                style={{
                  background: ACCENT,
                  color: "#111827",
                  border: "none",
                  borderRadius: 8,
                  padding: "8px 16px",
                  fontWeight: 700,
                  cursor: "pointer",
                }}
              >
                Print Rx Sheet
              </button>
              <button
                type="button"
                onClick={() => setPrintRx(null)}
                style={{
                  background: "#f3f4f6",
                  color: "#111827",
                  border: "none",
                  borderRadius: 8,
                  padding: "8px 14px",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </Layout>
  );
}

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
  padding: "8px 10px",
  borderRadius: 8,
  border: "1px solid #d1d5db",
  fontSize: 13,
  boxSizing: "border-box",
};
