import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { clinicApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const PAY_TABS = [
  { key: "all", label: "All Invoices" },
  { key: "unpaid", label: "Unpaid" },
  { key: "partial", label: "Partial" },
  { key: "paid", label: "Paid" },
];

const PAY_BADGE = {
  paid: { bg: "#dcfce7", color: "#166534", label: "Paid" },
  partial: { bg: "#fef3c7", color: "#92400e", label: "Partial" },
  unpaid: { bg: "#fee2e2", color: "#991b1b", label: "Unpaid" },
};

export default function ClinicBilling({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [searchParams, setSearchParams] = useSearchParams();

  const [invoices, setInvoices] = useState([]);
  const [summary, setSummary] = useState({
    total_billed: 0,
    total_collected: 0,
    pending_dues: 0,
    invoice_count: 0,
  });
  const [patients, setPatients] = useState([]);
  const [services, setServices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [statusTab, setStatusTab] = useState("all");
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);

  // Create Invoice Modal
  const [showModal, setShowModal] = useState(false);
  const [invForm, setInvForm] = useState({
    patient_id: "",
    appointment_id: "",
    discount: "0",
    payment_status: "paid",
    amount_paid: "",
    payment_method: "cash",
    notes: "",
  });
  const [lineItems, setLineItems] = useState([{ service_id: "", description: "General Consultation", quantity: 1, unit_price: 1500 }]);
  const [saving, setSaving] = useState(false);
  const [selectedServiceId, setSelectedServiceId] = useState("");

  // Printable Receipt
  const [receiptInv, setReceiptInv] = useState(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = {};
      if (statusTab !== "all") params.payment_status = statusTab;
      if (search.trim()) params.search = search.trim();
      const [invRes, patRes, srvRes] = await Promise.all([
        clinicApi.listInvoices(params),
        clinicApi.listPatients({}),
        clinicApi.listServices({ active_only: 1 }),
      ]);
      setInvoices(invRes.data?.results || []);
      if (invRes.data?.summary) setSummary(invRes.data.summary);
      setPatients(patRes.data?.results || []);
      const srvList = srvRes.data?.results || [];
      setServices(srvList);
      if (srvList.length && !selectedServiceId) setSelectedServiceId(String(srvList[0].id));
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load clinic invoices.");
    } finally {
      setLoading(false);
    }
  }, [statusTab, search, selectedServiceId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  // Auto-open Create Invoice modal when navigated from Appointment (?patient_id=&appointment_id=)
  useEffect(() => {
    const pid = searchParams.get("patient_id") || "";
    const aid = searchParams.get("appointment_id") || "";
    if (!pid && !aid) return;

    const prefillFromAppointment = async () => {
      let defaultItems = [{ service_id: "", description: "OPD Consultation", quantity: 1, unit_price: 1500 }];
      let resolvedPatientId = pid;
      if (aid) {
        try {
          const res = await clinicApi.getAppointment(aid);
          const appt = res.data;
          if (appt.patient_id) resolvedPatientId = String(appt.patient_id);
          defaultItems = [
            {
              service_id: appt.service_id ? String(appt.service_id) : "",
              description: `${appt.service_name || appt.visit_type_label || "Consultation"} — ${appt.doctor_name}`,
              quantity: 1,
              unit_price: Number(appt.fee || 0),
            },
          ];
        } catch {
          // fallback cleanly
        }
      }
      setInvForm({
        patient_id: resolvedPatientId,
        appointment_id: aid,
        discount: "0",
        payment_status: "paid",
        amount_paid: "",
        payment_method: "cash",
        notes: "",
      });
      setLineItems(defaultItems);
      setShowModal(true);
      setSearchParams({}, { replace: true });
    };

    prefillFromAppointment();
  }, [searchParams, setSearchParams]);

  const subtotal = useMemo(
    () => lineItems.reduce((acc, it) => acc + Number(it.quantity || 1) * Number(it.unit_price || 0), 0),
    [lineItems]
  );
  const netTotal = useMemo(
    () => Math.max(0, subtotal - Math.max(0, Number(invForm.discount || 0))),
    [subtotal, invForm.discount]
  );

  const openNewModal = () => {
    setInvForm({
      patient_id: patients[0] ? String(patients[0].id) : "",
      appointment_id: "",
      discount: "0",
      payment_status: "paid",
      amount_paid: "",
      payment_method: "cash",
      notes: "",
    });
    setLineItems([{ service_id: "", description: "General Consultation", quantity: 1, unit_price: 1500 }]);
    setShowModal(true);
  };

  const addServiceItem = () => {
    const srv = services.find((s) => String(s.id) === String(selectedServiceId));
    if (!srv) return;
    setLineItems((prev) => [
      ...prev,
      { service_id: String(srv.id), description: srv.name, quantity: 1, unit_price: Number(srv.price || 0) },
    ]);
  };

  const addCustomRow = () => {
    setLineItems((prev) => [...prev, { service_id: "", description: "", quantity: 1, unit_price: 0 }]);
  };

  const updateItem = (idx, field, val) => {
    setLineItems((prev) => prev.map((it, i) => (i === idx ? { ...it, [field]: val } : it)));
  };

  const removeItem = (idx) => {
    setLineItems((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleCreateInvoice = async (e) => {
    e.preventDefault();
    if (!invForm.patient_id) return;
    setSaving(true);
    setError("");
    try {
      const payload = {
        patient_id: Number(invForm.patient_id),
        appointment_id: invForm.appointment_id ? Number(invForm.appointment_id) : null,
        discount: Number(invForm.discount || 0),
        payment_status: invForm.payment_status,
        amount_paid: invForm.amount_paid === "" ? undefined : Number(invForm.amount_paid),
        payment_method: invForm.payment_method,
        notes: invForm.notes,
        items: lineItems
          .filter((it) => String(it.description || "").trim())
          .map((it) => ({
            service_id: it.service_id ? Number(it.service_id) : null,
            description: it.description,
            quantity: Number(it.quantity || 1),
            unit_price: Number(it.unit_price || 0),
          })),
      };
      const res = await clinicApi.addInvoice(payload);
      setShowModal(false);
      setReceiptInv(res.data);
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not create clinic invoice.");
    } finally {
      setSaving(false);
    }
  };

  const handleMarkPaid = async (inv) => {
    setBusyId(inv.id);
    try {
      await clinicApi.patchInvoice(inv.id, { payment_status: "paid" });
      await loadAll();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not mark invoice paid.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Layout title="Clinic Billing & Invoices">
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
              Clinic Billing &amp; Invoices
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              OPD consultation &amp; procedure invoicing with automatic appointment payment sync and printable receipts.
            </p>
          </div>
          <button
            type="button"
            onClick={openNewModal}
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
            + Create Invoice
          </button>
        </div>

        {/* KPI Strip */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
            gap: 14,
            marginBottom: 18,
          }}
        >
          {[
            { label: "Total Billed", value: formatMoney(summary.total_billed), accent: "#111827" },
            { label: "Total Collected", value: formatMoney(summary.total_collected), accent: "#047857" },
            { label: "Pending Dues", value: formatMoney(summary.pending_dues), accent: "#dc2626" },
            { label: "Total Invoices", value: summary.invoice_count ?? 0, accent: "#6d28d9" },
          ].map((k) => (
            <div key={k.label} style={cardStyle}>
              <div style={{ fontSize: 12, fontWeight: 600, color: "#6b7280", marginBottom: 5 }}>{k.label}</div>
              <div style={{ fontSize: 23, fontWeight: 800, color: k.accent }}>{k.value}</div>
            </div>
          ))}
        </div>

        {/* Filters */}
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
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {PAY_TABS.map((t) => {
              const active = statusTab === t.key;
              return (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => setStatusTab(t.key)}
                  style={{
                    padding: "7px 14px",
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
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search invoice #, patient, CLN code..."
            style={{
              padding: "8px 13px",
              borderRadius: 10,
              border: "1px solid #d1d5db",
              fontSize: 13,
              minWidth: 240,
              background: "#fff",
            }}
          />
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

        {/* Invoices Table */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e5e7eb",
            borderRadius: 14,
            overflow: "hidden",
          }}
        >
          {loading ? (
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>Loading invoices...</div>
          ) : invoices.length === 0 ? (
            <div style={{ padding: 44, textAlign: "center", color: "#6b7280" }}>No invoices found.</div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Invoice #</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Patient</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Line Items</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Total / Paid</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563" }}>Status</th>
                    <th style={{ padding: "12px 14px", color: "#4b5563", textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {invoices.map((inv) => {
                    const badge = PAY_BADGE[inv.payment_status] || PAY_BADGE.unpaid;
                    return (
                      <tr key={inv.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                        <td style={{ padding: "12px 14px", fontWeight: 700, color: "#111827" }}>
                          <div>{inv.invoice_number}</div>
                          <div style={{ fontSize: 11, fontWeight: 400, color: "#6b7280" }}>
                            {inv.created_at ? inv.created_at.slice(0, 10) : ""}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 700 }}>{inv.patient_name}</div>
                          <div style={{ fontSize: 12, color: "#6b7280" }}>{inv.patient_code}</div>
                        </td>
                        <td style={{ padding: "12px 14px", maxWidth: 280 }}>
                          {(inv.items || []).map((it) => (
                            <div key={it.id} style={{ fontSize: 12, color: "#374151" }}>
                              {it.quantity}× {it.description}
                            </div>
                          ))}
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 700 }}>{formatMoney(inv.total_amount)}</div>
                          <div style={{ fontSize: 11, color: "#6b7280" }}>
                            Paid: {formatMoney(inv.amount_paid)} · {inv.payment_method_label}
                          </div>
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
                          <div style={{ display: "inline-flex", gap: 6 }}>
                            {inv.payment_status !== "paid" && (
                              <button
                                type="button"
                                disabled={busyId === inv.id}
                                onClick={() => handleMarkPaid(inv)}
                                style={{
                                  background: "#dcfce7",
                                  color: "#166534",
                                  border: "none",
                                  borderRadius: 7,
                                  padding: "5px 10px",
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
                              onClick={() => setReceiptInv(inv)}
                              style={{
                                background: "#f3f4f6",
                                color: "#111827",
                                border: "none",
                                borderRadius: 7,
                                padding: "5px 10px",
                                fontSize: 11,
                                fontWeight: 700,
                                cursor: "pointer",
                              }}
                            >
                              Receipt
                            </button>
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

      {/* Create Invoice Modal */}
      {showModal && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 680 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 18, fontWeight: 700 }}>Create Clinic Invoice</h2>
              <button type="button" onClick={() => setShowModal(false)} style={closeBtnStyle}>
                ✕
              </button>
            </div>
            <form onSubmit={handleCreateInvoice} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div>
                <label style={labelStyle}>Patient</label>
                <select
                  required
                  value={invForm.patient_id}
                  onChange={(e) => setInvForm((p) => ({ ...p, patient_id: e.target.value }))}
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

              {/* Quick Service Picker */}
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <select
                  value={selectedServiceId}
                  onChange={(e) => setSelectedServiceId(e.target.value)}
                  style={{ ...inputStyle, flex: 1 }}
                >
                  {services.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} — {formatMoney(s.price)}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={addServiceItem}
                  style={{
                    background: "rgba(255,119,255,0.2)",
                    color: "#111827",
                    border: `1px solid ${ACCENT}`,
                    borderRadius: 8,
                    padding: "8px 12px",
                    fontSize: 12,
                    fontWeight: 700,
                    cursor: "pointer",
                  }}
                >
                  + Add Service
                </button>
                <button
                  type="button"
                  onClick={addCustomRow}
                  style={{
                    background: "#f3f4f6",
                    color: "#111827",
                    border: "none",
                    borderRadius: 8,
                    padding: "8px 12px",
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  + Custom Item
                </button>
              </div>

              {/* Line Items */}
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {lineItems.map((it, idx) => (
                  <div key={idx} style={{ display: "grid", gridTemplateColumns: "2fr 0.6fr 1fr auto", gap: 6 }}>
                    <input
                      required
                      placeholder="Description"
                      value={it.description}
                      onChange={(e) => updateItem(idx, "description", e.target.value)}
                      style={inputStyle}
                    />
                    <input
                      type="number"
                      min="1"
                      value={it.quantity}
                      onChange={(e) => updateItem(idx, "quantity", e.target.value)}
                      style={inputStyle}
                    />
                    <input
                      type="number"
                      min="0"
                      value={it.unit_price}
                      onChange={(e) => updateItem(idx, "unit_price", e.target.value)}
                      style={inputStyle}
                    />
                    {lineItems.length > 1 && (
                      <button
                        type="button"
                        onClick={() => removeItem(idx)}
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

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr 1fr", gap: 8 }}>
                <div>
                  <label style={labelStyle}>Discount ({currLabel})</label>
                  <input
                    type="number"
                    min="0"
                    value={invForm.discount}
                    onChange={(e) => setInvForm((p) => ({ ...p, discount: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Payment Status</label>
                  <select
                    value={invForm.payment_status}
                    onChange={(e) => setInvForm((p) => ({ ...p, payment_status: e.target.value }))}
                    style={inputStyle}
                  >
                    <option value="paid">Paid</option>
                    <option value="partial">Partial</option>
                    <option value="unpaid">Unpaid</option>
                  </select>
                </div>
                <div>
                  <label style={labelStyle}>Amount Paid ({currLabel})</label>
                  <input
                    type="number"
                    min="0"
                    placeholder={invForm.payment_status === "paid" ? String(netTotal) : "0"}
                    value={invForm.amount_paid}
                    onChange={(e) => setInvForm((p) => ({ ...p, amount_paid: e.target.value }))}
                    style={inputStyle}
                  />
                </div>
                <div>
                  <label style={labelStyle}>Method</label>
                  <select
                    value={invForm.payment_method}
                    onChange={(e) => setInvForm((p) => ({ ...p, payment_method: e.target.value }))}
                    style={inputStyle}
                  >
                    <option value="cash">Cash</option>
                    <option value="card">Card</option>
                    <option value="online">Online</option>
                  </select>
                </div>
              </div>

              <div
                style={{
                  background: "#f9fafb",
                  border: "1px solid #e5e7eb",
                  borderRadius: 10,
                  padding: 12,
                  display: "flex",
                  justifyContent: "space-between",
                  fontWeight: 800,
                  fontSize: 15,
                }}
              >
                <span>Net Payable</span>
                <span>{formatMoney(netTotal)}</span>
              </div>

              <button
                type="submit"
                disabled={saving}
                style={{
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
                {saving ? "Generating..." : "Create Invoice & Print Receipt"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Printable Receipt Modal */}
      {receiptInv && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 460 }}>
            <div className="no-print" style={{ display: "flex", justifyContent: "space-between", marginBottom: 12 }}>
              <span style={{ fontWeight: 700 }}>Clinic Billing Receipt</span>
              <button type="button" onClick={() => setReceiptInv(null)} style={closeBtnStyle}>
                ✕
              </button>
            </div>
            <div style={{ border: "1px dashed #d1d5db", borderRadius: 10, padding: 16 }}>
              <div style={{ textAlign: "center", marginBottom: 12 }}>
                <div style={{ fontSize: 18, fontWeight: 800 }}>
                  {receiptInv.clinic?.name || "CareFirst Polyclinic"}
                </div>
                {receiptInv.clinic?.address && (
                  <div style={{ fontSize: 12, color: "#6b7280" }}>{receiptInv.clinic.address}</div>
                )}
              </div>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  fontSize: 12,
                  borderTop: "1px solid #e5e7eb",
                  borderBottom: "1px solid #e5e7eb",
                  padding: "8px 0",
                  marginBottom: 10,
                }}
              >
                <div>
                  <div><strong>Invoice:</strong> {receiptInv.invoice_number}</div>
                  <div><strong>Patient:</strong> {receiptInv.patient_name} ({receiptInv.patient_code})</div>
                </div>
                <div style={{ textAlign: "right" }}>
                  <div>{receiptInv.created_at ? receiptInv.created_at.slice(0, 10) : ""}</div>
                  <div>{receiptInv.payment_status_label} ({receiptInv.payment_method_label})</div>
                </div>
              </div>
              <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse", marginBottom: 10 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "4px 0" }}>Description</th>
                    <th style={{ padding: "4px 0", textAlign: "center" }}>Qty</th>
                    <th style={{ padding: "4px 0", textAlign: "right" }}>Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {(receiptInv.items || []).map((it) => (
                    <tr key={it.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "5px 0" }}>{it.description}</td>
                      <td style={{ padding: "5px 0", textAlign: "center" }}>{it.quantity}</td>
                      <td style={{ padding: "5px 0", textAlign: "right" }}>{formatMoney(it.line_total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div style={{ fontSize: 13, borderTop: "1px solid #e5e7eb", paddingTop: 8 }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span>Subtotal</span>
                  <span>{formatMoney(receiptInv.subtotal)}</span>
                </div>
                {Number(receiptInv.discount || 0) > 0 && (
                  <div style={{ display: "flex", justifyContent: "space-between", color: "#047857" }}>
                    <span>Discount</span>
                    <span>− {formatMoney(receiptInv.discount)}</span>
                  </div>
                )}
                <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 800, marginTop: 4 }}>
                  <span>Total</span>
                  <span>{formatMoney(receiptInv.total_amount)}</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginTop: 4 }}>
                  <span>Amount Paid</span>
                  <span>{formatMoney(receiptInv.amount_paid)}</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, fontWeight: 700 }}>
                  <span>Balance Due</span>
                  <span>{formatMoney(receiptInv.balance_due)}</span>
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
                Print Receipt
              </button>
              <button
                type="button"
                onClick={() => setReceiptInv(null)}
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

const cardStyle = {
  background: "#fff",
  border: "1px solid #e5e7eb",
  borderRadius: 14,
  padding: 16,
  boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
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
  padding: "8px 10px",
  borderRadius: 8,
  border: "1px solid #d1d5db",
  fontSize: 13,
  boxSizing: "border-box",
};
