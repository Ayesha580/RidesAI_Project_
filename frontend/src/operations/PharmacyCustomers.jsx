import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { pharmacyApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

export default function PharmacyCustomers({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const [customers, setCustomers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");

  // Add Customer modal
  const [showAdd, setShowAdd] = useState(false);
  const [addForm, setAddForm] = useState({
    full_name: "",
    phone: "",
    email: "",
    address: "",
    allergies: "",
    chronic_conditions: "",
  });
  const [savingAdd, setSavingAdd] = useState(false);

  // Customer 360 Drawer
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [drawerTab, setDrawerTab] = useState("orders");
  const [medicines, setMedicines] = useState([]);
  const [refillForm, setRefillForm] = useState({
    medicine_id: "",
    dosage_days: "30",
    next_refill_date: "",
  });
  const [savingRefill, setSavingRefill] = useState(false);

  const loadCustomers = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = search.trim() ? { search: search.trim() } : {};
      const res = await pharmacyApi.listCustomers(params);
      setCustomers(res.data?.results || []);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load pharmacy customers.");
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  const openCustomer360 = async (id) => {
    setSelectedId(id);
    setDrawerTab("orders");
    setLoadingDetail(true);
    try {
      const [detRes, medRes] = await Promise.all([
        pharmacyApi.getCustomer(id),
        medicines.length ? Promise.resolve({ data: { results: medicines } }) : pharmacyApi.listMedicines({}),
      ]);
      setDetail(detRes.data);
      const medList = medRes.data?.results || [];
      setMedicines(medList);
      if (medList.length && !refillForm.medicine_id) {
        setRefillForm((p) => ({ ...p, medicine_id: String(medList[0].id) }));
      }
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load customer 360 profile.");
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleAddCustomer = async (e) => {
    e.preventDefault();
    setSavingAdd(true);
    setError("");
    try {
      await pharmacyApi.createCustomer(addForm);
      setShowAdd(false);
      setAddForm({ full_name: "", phone: "", email: "", address: "", allergies: "", chronic_conditions: "" });
      await loadCustomers();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not create customer.");
    } finally {
      setSavingAdd(false);
    }
  };

  const handleAddRefill = async (e) => {
    e.preventDefault();
    if (!selectedId || !refillForm.medicine_id) return;
    setSavingRefill(true);
    try {
      await pharmacyApi.createRefill({
        customer_id: selectedId,
        medicine_id: Number(refillForm.medicine_id),
        dosage_days: Number(refillForm.dosage_days || 30),
        next_refill_date: refillForm.next_refill_date || undefined,
      });
      setRefillForm((p) => ({ ...p, next_refill_date: "" }));
      const detRes = await pharmacyApi.getCustomer(selectedId);
      setDetail(detRes.data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not add refill reminder.");
    } finally {
      setSavingRefill(false);
    }
  };

  const handleRefillStatus = async (refillId, status) => {
    try {
      await pharmacyApi.updateRefill(refillId, { status });
      const detRes = await pharmacyApi.getCustomer(selectedId);
      setDetail(detRes.data);
    } catch {
      // ignore
    }
  };

  return (
    <Layout title="Pharmacy Customers & Refills">
      <div style={{ maxWidth: 1240, margin: "0 auto", padding: "8px 4px 32px" }}>
        {/* Header */}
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
              Pharmacy Customers &amp; Refills
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Auto-linked from POS &amp; WhatsApp orders with 360° medication history, allergies, and refill reminders.
            </p>
          </div>
          <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name, phone, email..."
              style={{
                padding: "8px 14px",
                borderRadius: 10,
                border: "1px solid #d1d5db",
                fontSize: 13,
                minWidth: 220,
                background: "#fff",
              }}
            />
            <button
              type="button"
              onClick={() => setShowAdd(true)}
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
              + Add Customer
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

        {/* Customers Table */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e5e7eb",
            borderRadius: 14,
            overflow: "hidden",
          }}
        >
          {loading ? (
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280" }}>Loading customers...</div>
          ) : customers.length === 0 ? (
            <div style={{ padding: 48, textAlign: "center", color: "#6b7280" }}>
              No customers yet. Customers are auto-created on every POS or delivery order.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Customer</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Phone</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Chronic / Allergies</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Total Orders</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563", textAlign: "right" }}>
                      Profile
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {customers.map((c) => (
                    <tr key={c.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 700, color: "#111827" }}>{c.full_name}</div>
                        <div style={{ fontSize: 12, color: "#6b7280" }}>{c.address || c.email || "—"}</div>
                      </td>
                      <td style={{ padding: "12px 14px", fontWeight: 500 }}>{c.phone}</td>
                      <td style={{ padding: "12px 14px" }}>
                        {c.chronic_conditions && (
                          <span
                            style={{
                              display: "inline-block",
                              background: "#e0f2fe",
                              color: "#075985",
                              fontSize: 11,
                              fontWeight: 600,
                              padding: "2px 8px",
                              borderRadius: 999,
                              marginRight: 6,
                            }}
                          >
                            {c.chronic_conditions}
                          </span>
                        )}
                        {c.allergies && (
                          <span
                            style={{
                              display: "inline-block",
                              background: "#fef3c7",
                              color: "#92400e",
                              fontSize: 11,
                              fontWeight: 600,
                              padding: "2px 8px",
                              borderRadius: 999,
                            }}
                          >
                            Allergy: {c.allergies}
                          </span>
                        )}
                        {!c.chronic_conditions && !c.allergies && (
                          <span style={{ color: "#9ca3af", fontSize: 12 }}>None noted</span>
                        )}
                      </td>
                      <td style={{ padding: "12px 14px", fontWeight: 700 }}>{c.orders_count}</td>
                      <td style={{ padding: "12px 14px", textAlign: "right" }}>
                        <button
                          type="button"
                          onClick={() => openCustomer360(c.id)}
                          style={{
                            background: "rgba(255,119,255,0.18)",
                            color: "#111827",
                            border: `1px solid ${ACCENT}`,
                            borderRadius: 8,
                            padding: "6px 12px",
                            fontSize: 12,
                            fontWeight: 700,
                            cursor: "pointer",
                          }}
                        >
                          View 360°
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

      {/* Customer 360° Slide-Over Drawer */}
      {selectedId && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(17,24,39,0.45)",
            display: "flex",
            justifyContent: "flex-end",
            zIndex: 1000,
          }}
          onClick={() => setSelectedId(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              background: "#fff",
              width: "100%",
              maxWidth: 560,
              height: "100%",
              overflowY: "auto",
              padding: 24,
              boxShadow: "-10px 0 40px rgba(0,0,0,0.18)",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>Customer 360°</h2>
              <button
                type="button"
                onClick={() => setSelectedId(null)}
                style={{ background: "#f3f4f6", border: "none", borderRadius: 8, width: 30, height: 30, cursor: "pointer" }}
              >
                ✕
              </button>
            </div>

            {loadingDetail || !detail ? (
              <div style={{ padding: 30, textAlign: "center", color: "#6b7280" }}>Loading profile...</div>
            ) : (
              <>
                <div
                  style={{
                    background: "#f9fafb",
                    border: "1px solid #e5e7eb",
                    borderRadius: 12,
                    padding: 14,
                    marginBottom: 16,
                  }}
                >
                  <div style={{ fontSize: 17, fontWeight: 700, color: "#111827" }}>{detail.full_name}</div>
                  <div style={{ fontSize: 13, color: "#4b5563", marginTop: 2 }}>
                    {detail.phone} {detail.email ? `· ${detail.email}` : ""}
                  </div>
                  {detail.address && (
                    <div style={{ fontSize: 12, color: "#6b7280", marginTop: 4 }}>{detail.address}</div>
                  )}
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                    {detail.chronic_conditions && (
                      <span style={{ background: "#e0f2fe", color: "#075985", fontSize: 11, fontWeight: 600, padding: "2px 8px", borderRadius: 999 }}>
                        {detail.chronic_conditions}
                      </span>
                    )}
                    {detail.allergies && (
                      <span style={{ background: "#fef3c7", color: "#92400e", fontSize: 11, fontWeight: 600, padding: "2px 8px", borderRadius: 999 }}>
                        Allergies: {detail.allergies}
                      </span>
                    )}
                  </div>
                </div>

                {/* Drawer Tabs */}
                <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                  {[
                    { key: "orders", label: `Orders (${(detail.orders || []).length})` },
                    { key: "rx", label: `Rx Uploads (${(detail.rx_uploads || []).length})` },
                    { key: "refills", label: `Refills (${(detail.refill_reminders || []).length})` },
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

                {drawerTab === "orders" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    {(detail.orders || []).length === 0 ? (
                      <div style={{ color: "#6b7280", fontSize: 13 }}>No orders yet.</div>
                    ) : (
                      detail.orders.map((o) => (
                        <div
                          key={o.id}
                          style={{ border: "1px solid #e5e7eb", borderRadius: 10, padding: 12, fontSize: 13 }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                            <span>{o.order_number}</span>
                            <span>{formatMoney(o.total_amount)}</span>
                          </div>
                          <div style={{ fontSize: 12, color: "#6b7280", margin: "4px 0" }}>
                            {o.status_label} · {o.order_type_label}
                          </div>
                          {(o.items || []).map((it) => (
                            <div key={it.id} style={{ fontSize: 12, color: "#374151" }}>
                              {it.quantity}× {it.medicine_name}
                            </div>
                          ))}
                        </div>
                      ))
                    )}
                  </div>
                )}

                {drawerTab === "rx" && (
                  <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                    {(detail.rx_uploads || []).length === 0 ? (
                      <div style={{ color: "#6b7280", fontSize: 13 }}>No prescription uploads yet.</div>
                    ) : (
                      detail.rx_uploads.map((rx) => (
                        <div
                          key={rx.id}
                          style={{ border: "1px solid #e5e7eb", borderRadius: 10, padding: 12, fontSize: 13 }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                            <span>{rx.order_number || `Rx #${rx.id}`}</span>
                            <span>{rx.status_label}</span>
                          </div>
                          {rx.doctor_name && (
                            <div style={{ fontSize: 12, color: "#4b5563" }}>Doctor: {rx.doctor_name}</div>
                          )}
                          {rx.review_notes && (
                            <div style={{ fontSize: 12, color: "#6b7280", marginTop: 4 }}>{rx.review_notes}</div>
                          )}
                        </div>
                      ))
                    )}
                  </div>
                )}

                {drawerTab === "refills" && (
                  <div>
                    <form
                      onSubmit={handleAddRefill}
                      style={{
                        background: "#f9fafb",
                        border: "1px solid #e5e7eb",
                        borderRadius: 10,
                        padding: 12,
                        marginBottom: 14,
                        display: "flex",
                        flexDirection: "column",
                        gap: 8,
                      }}
                    >
                      <div style={{ fontSize: 12, fontWeight: 700 }}>+ Add Refill Reminder</div>
                      <select
                        value={refillForm.medicine_id}
                        onChange={(e) => setRefillForm((p) => ({ ...p, medicine_id: e.target.value }))}
                        style={inputStyle}
                      >
                        {medicines.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.brand_name} ({m.dosage_strength || m.generic_name})
                          </option>
                        ))}
                      </select>
                      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                        <input
                          type="number"
                          min="1"
                          max="365"
                          value={refillForm.dosage_days}
                          onChange={(e) => setRefillForm((p) => ({ ...p, dosage_days: e.target.value }))}
                          placeholder="Dosage days (e.g. 30)"
                          style={inputStyle}
                        />
                        <input
                          type="date"
                          value={refillForm.next_refill_date}
                          onChange={(e) => setRefillForm((p) => ({ ...p, next_refill_date: e.target.value }))}
                          style={inputStyle}
                        />
                      </div>
                      <button
                        type="submit"
                        disabled={savingRefill}
                        style={{
                          background: ACCENT,
                          color: "#111827",
                          border: "none",
                          borderRadius: 8,
                          padding: "8px 12px",
                          fontWeight: 700,
                          fontSize: 12,
                          cursor: "pointer",
                        }}
                      >
                        {savingRefill ? "Saving..." : "Schedule Refill Reminder"}
                      </button>
                    </form>

                    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                      {(detail.refill_reminders || []).length === 0 ? (
                        <div style={{ color: "#6b7280", fontSize: 13 }}>No refill reminders scheduled.</div>
                      ) : (
                        detail.refill_reminders.map((r) => (
                          <div
                            key={r.id}
                            style={{
                              border: "1px solid #e5e7eb",
                              borderRadius: 10,
                              padding: 12,
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              gap: 10,
                            }}
                          >
                            <div>
                              <div style={{ fontWeight: 700, fontSize: 13 }}>{r.medicine_name}</div>
                              <div style={{ fontSize: 12, color: "#6b7280" }}>
                                Every {r.dosage_days} days · Next: <strong>{r.next_refill_date}</strong>
                              </div>
                            </div>
                            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                              {r.status === "upcoming" && (
                                <button
                                  type="button"
                                  onClick={() => handleRefillStatus(r.id, "completed")}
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
                                  Complete
                                </button>
                              )}
                              <span
                                style={{
                                  fontSize: 11,
                                  fontWeight: 700,
                                  padding: "3px 8px",
                                  borderRadius: 999,
                                  background: r.status === "completed" ? "#dcfce7" : "#fef3c7",
                                  color: r.status === "completed" ? "#166534" : "#92400e",
                                }}
                              >
                                {r.status_label}
                              </span>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {/* Add Customer Modal */}
      {showAdd && (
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
          <div style={{ background: "#fff", borderRadius: 16, padding: 22, width: "100%", maxWidth: 460 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>Add Pharmacy Customer</h2>
              <button
                type="button"
                onClick={() => setShowAdd(false)}
                style={{ background: "#f3f4f6", border: "none", borderRadius: 8, width: 28, height: 28, cursor: "pointer" }}
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleAddCustomer} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <input
                required
                placeholder="Full Name"
                value={addForm.full_name}
                onChange={(e) => setAddForm((p) => ({ ...p, full_name: e.target.value }))}
                style={inputStyle}
              />
              <input
                required
                placeholder="Phone (+92300...)"
                value={addForm.phone}
                onChange={(e) => setAddForm((p) => ({ ...p, phone: e.target.value }))}
                style={inputStyle}
              />
              <input
                placeholder="Email (optional)"
                value={addForm.email}
                onChange={(e) => setAddForm((p) => ({ ...p, email: e.target.value }))}
                style={inputStyle}
              />
              <input
                placeholder="Delivery Address"
                value={addForm.address}
                onChange={(e) => setAddForm((p) => ({ ...p, address: e.target.value }))}
                style={inputStyle}
              />
              <input
                placeholder="Known Allergies (optional)"
                value={addForm.allergies}
                onChange={(e) => setAddForm((p) => ({ ...p, allergies: e.target.value }))}
                style={inputStyle}
              />
              <input
                placeholder="Chronic Conditions (optional)"
                value={addForm.chronic_conditions}
                onChange={(e) => setAddForm((p) => ({ ...p, chronic_conditions: e.target.value }))}
                style={inputStyle}
              />
              <button
                type="submit"
                disabled={savingAdd}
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
                {savingAdd ? "Saving..." : "Save Customer"}
              </button>
            </form>
          </div>
        </div>
      )}
    </Layout>
  );
}

const inputStyle = {
  width: "100%",
  padding: "9px 12px",
  borderRadius: 8,
  border: "1px solid #d1d5db",
  fontSize: 13,
  boxSizing: "border-box",
};
