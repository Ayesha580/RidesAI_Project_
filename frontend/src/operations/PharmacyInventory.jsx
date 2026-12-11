import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { pharmacyApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const CATEGORIES = [
  { value: "tablet", label: "Tablet" },
  { value: "capsule", label: "Capsule" },
  { value: "syrup", label: "Syrup" },
  { value: "injection", label: "Injection" },
  { value: "ointment", label: "Ointment" },
  { value: "drops", label: "Drops" },
  { value: "device", label: "Medical Device" },
  { value: "otc", label: "OTC" },
  { value: "other", label: "Other" },
];

const FILTER_PILLS = [
  { key: "all", label: "All Medicines" },
  { key: "rx", label: "Rx Required" },
  { key: "otc", label: "OTC" },
  { key: "low_stock", label: "Low Stock" },
  { key: "expiring_soon", label: "Expiring Soon" },
];

const EMPTY_MED_FORM = {
  brand_name: "",
  generic_name: "",
  sku: "",
  category: "tablet",
  manufacturer: "",
  dosage_strength: "",
  requires_prescription: false,
  reorder_level: "10",
  unit_price: "",
};

const EMPTY_BATCH_FORM = {
  batch_number: "",
  expiry_date: "",
  quantity_available: "",
  cost_price: "",
  retail_price: "",
  supplier_name: "",
};

export default function PharmacyInventory({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);

  const [medicines, setMedicines] = useState([]);
  const [summary, setSummary] = useState({
    total_medicines: 0,
    low_stock_count: 0,
    expiring_in_30_days: 0,
    expired_batches: 0,
    total_inventory_value: 0,
  });

  // Filters
  const [search, setSearch] = useState("");
  const [pillFilter, setPillFilter] = useState("all");
  const [catFilter, setCatFilter] = useState("all");

  // UI states
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState("");
  const [error, setError] = useState("");

  // Modals
  const [showMedModal, setShowMedModal] = useState(false);
  const [editingMed, setEditingMed] = useState(null);
  const [medForm, setMedForm] = useState(EMPTY_MED_FORM);

  const [batchModalMed, setBatchModalMed] = useState(null);
  const [batchForm, setBatchForm] = useState(EMPTY_BATCH_FORM);

  const [viewBatchesMed, setViewBatchesMed] = useState(null);
  const [batchesLoading, setBatchesLoading] = useState(false);

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(""), 3500);
  };

  const loadSummary = useCallback(async () => {
    try {
      const { data } = await pharmacyApi.getInventorySummary();
      if (data) setSummary(data);
    } catch {
      // non-blocking
    }
  }, []);

  const loadMedicines = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError("");
    try {
      const params = {};
      if (search.trim()) params.search = search.trim();
      if (catFilter && catFilter !== "all") params.category = catFilter;
      if (pillFilter === "rx") params.requires_rx = "1";
      if (pillFilter === "otc") params.requires_rx = "0";
      if (pillFilter === "low_stock") params.low_stock = "1";
      if (pillFilter === "expiring_soon") params.expiring_soon = "1";
      const { data } = await pharmacyApi.listMedicines(params);
      setMedicines(data?.results || []);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load pharmacy inventory.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [search, catFilter, pillFilter]);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  useEffect(() => {
    loadMedicines();
  }, [loadMedicines]);

  const refreshAll = async () => {
    await Promise.all([loadMedicines(true), loadSummary()]);
  };

  const openAddMed = () => {
    setEditingMed(null);
    setMedForm(EMPTY_MED_FORM);
    setShowMedModal(true);
  };

  const openEditMed = (m) => {
    setEditingMed(m);
    setMedForm({
      brand_name: m.brand_name || "",
      generic_name: m.generic_name || "",
      sku: m.sku || "",
      category: m.category || "tablet",
      manufacturer: m.manufacturer || "",
      dosage_strength: m.dosage_strength || "",
      requires_prescription: Boolean(m.requires_prescription),
      reorder_level: String(m.reorder_level ?? 10),
      unit_price: String(m.unit_price ?? ""),
    });
    setShowMedModal(true);
  };

  const handleSaveMedicine = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      const payload = {
        ...medForm,
        reorder_level: Number(medForm.reorder_level || 10),
        unit_price: Number(medForm.unit_price || 0),
      };
      if (editingMed) {
        await pharmacyApi.updateMedicine(editingMed.id, payload);
        showToast(`Updated ${medForm.brand_name}.`);
      } else {
        await pharmacyApi.createMedicine(payload);
        showToast(`Added ${medForm.brand_name} to pharmacy inventory.`);
      }
      setShowMedModal(false);
      setEditingMed(null);
      await refreshAll();
    } catch (err) {
      const d = err?.response?.data;
      setError(d?.detail || d?.sku || d?.brand_name || "Could not save medicine.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteMed = async (m) => {
    if (!window.confirm(`Archive medicine "${m.brand_name}" (${m.sku})?`)) return;
    try {
      await pharmacyApi.deleteMedicine(m.id);
      showToast(`Archived ${m.brand_name}.`);
      await refreshAll();
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to archive medicine.");
    }
  };

  const openAddBatch = (m) => {
    setBatchModalMed(m);
    setBatchForm({
      ...EMPTY_BATCH_FORM,
      retail_price: String(m.unit_price ?? ""),
    });
  };

  const handleAddBatch = async (e) => {
    e.preventDefault();
    if (!batchModalMed) return;
    setSaving(true);
    setError("");
    try {
      const payload = {
        ...batchForm,
        quantity_available: Number(batchForm.quantity_available || 0),
        cost_price: Number(batchForm.cost_price || 0),
        retail_price: batchForm.retail_price !== "" ? Number(batchForm.retail_price) : undefined,
      };
      await pharmacyApi.addMedicineBatch(batchModalMed.id, payload);
      showToast(`Added batch ${batchForm.batch_number} (${payload.quantity_available} units) to ${batchModalMed.brand_name}.`);
      setBatchModalMed(null);
      await refreshAll();
      if (viewBatchesMed?.id === batchModalMed.id) {
        const { data } = await pharmacyApi.getMedicine(batchModalMed.id);
        setViewBatchesMed(data);
      }
    } catch (err) {
      const d = err?.response?.data;
      setError(d?.detail || d?.batch_number || d?.expiry_date || "Could not add stock batch.");
    } finally {
      setSaving(false);
    }
  };

  const openViewBatches = async (m) => {
    setViewBatchesMed(m);
    setBatchesLoading(true);
    try {
      const { data } = await pharmacyApi.getMedicine(m.id);
      setViewBatchesMed(data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load batches.");
    } finally {
      setBatchesLoading(false);
    }
  };

  const handleAdjustBatchQty = async (batch, delta) => {
    const nextQty = Math.max(0, Number(batch.quantity_available || 0) + delta);
    try {
      await pharmacyApi.adjustBatch(batch.id, { quantity_available: nextQty });
      showToast(`Updated batch ${batch.batch_number} stock to ${nextQty}.`);
      await refreshAll();
      if (viewBatchesMed) {
        const { data } = await pharmacyApi.getMedicine(viewBatchesMed.id);
        setViewBatchesMed(data);
      }
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to update batch stock.");
    }
  };

  const handleDeleteBatch = async (batch) => {
    if (!window.confirm(`Delete batch ${batch.batch_number}?`)) return;
    try {
      await pharmacyApi.removeBatch(batch.id);
      showToast(`Removed batch ${batch.batch_number}.`);
      await refreshAll();
      if (viewBatchesMed) {
        const { data } = await pharmacyApi.getMedicine(viewBatchesMed.id);
        setViewBatchesMed(data);
      }
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to delete batch.");
    }
  };

  return (
    <Layout
      title="Medicine Inventory & Batches"
      subtitle="Manage pharmacy medicines, salt/generic formulas, Rx flags, batch expiry tracking, and reorder alerts."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 16 }}>
        {/* Top KPI Cards */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          <div style={{ background: "#fff", border: `1.5px solid ${ACCENT}`, borderRadius: 14, padding: "14px 16px" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>💊 Total Medicines</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#0f172a", marginTop: 6 }}>{summary.total_medicines || 0}</div>
          </div>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 16px" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "#b91c1c" }}>📉 Low Stock Alerts</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#b91c1c", marginTop: 6 }}>{summary.low_stock_count || 0}</div>
          </div>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 16px" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "#b45309" }}>⏳ Expiring in 30 Days</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#b45309", marginTop: 6 }}>
              {summary.expiring_in_30_days || 0}
              {summary.expired_batches > 0 && (
                <span style={{ fontSize: 12, color: "#b91c1c", marginLeft: 8 }}>
                  ({summary.expired_batches} expired)
                </span>
              )}
            </div>
          </div>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 16px" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "#047857" }}>💳 Total Inventory Value</div>
            <div style={{ fontSize: 24, fontWeight: 800, color: "#047857", marginTop: 6 }}>
              {formatMoney(summary.total_inventory_value)}
            </div>
          </div>
        </div>

        {/* Search, Filter Pills & Primary Action */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: 14, display: "grid", gap: 10 }}>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", flex: "1 1 380px" }}>
              <input
                type="text"
                placeholder="Search Brand, Generic / Salt, SKU, or Manufacturer..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ flex: "1 1 240px", padding: "8px 12px", borderRadius: 10, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <select
                value={catFilter}
                onChange={(e) => setCatFilter(e.target.value)}
                style={{ padding: "8px 12px", borderRadius: 10, border: "1px solid #cbd5e1", fontSize: 13, background: "#fff" }}
              >
                <option value="all">All Categories</option>
                {CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>{c.label}</option>
                ))}
              </select>
            </div>
            <button
              type="button"
              onClick={openAddMed}
              style={{
                border: "none",
                background: ACCENT,
                color: "#240729",
                borderRadius: 10,
                padding: "9px 16px",
                fontSize: 12.5,
                fontWeight: 800,
                cursor: "pointer",
              }}
            >
              + Add Medicine
            </button>
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {FILTER_PILLS.map((p) => (
              <button
                key={p.key}
                type="button"
                onClick={() => setPillFilter(p.key)}
                style={{
                  border: pillFilter === p.key ? `1.5px solid ${ACCENT}` : "1px solid #e2e8f0",
                  background: pillFilter === p.key ? "#0f172a" : "#fff",
                  color: pillFilter === p.key ? "#fff" : "#475569",
                  borderRadius: 999,
                  padding: "5px 13px",
                  fontSize: 12,
                  fontWeight: 700,
                  cursor: "pointer",
                }}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        {toast && (
          <div style={{ padding: "10px 14px", borderRadius: 10, background: "#ecfdf5", border: "1px solid #a7f3d0", color: "#065f46", fontSize: 13, fontWeight: 600 }}>
            ✓ {toast}
          </div>
        )}
        {error && (
          <div style={{ padding: "10px 14px", borderRadius: 10, background: "#fef2f2", border: "1px solid #fecaca", color: "#991b1b", fontSize: 13, fontWeight: 600 }}>
            ⚠ {error}
          </div>
        )}

        {/* Medicines Table */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, overflow: "hidden" }}>
          {loading ? (
            <div style={{ padding: 44, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading pharmacy medicines...</div>
          ) : medicines.length === 0 ? (
            <div style={{ padding: 48, textAlign: "center", color: "#64748b", fontSize: 13 }}>
              No medicines match your filters. Click <strong>+ Add Medicine</strong> to add stock.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", textAlign: "left", color: "#475569" }}>
                    <th style={{ padding: "12px 14px", fontWeight: 700 }}>Brand &amp; SKU</th>
                    <th style={{ padding: "12px 14px", fontWeight: 700 }}>Generic / Salt</th>
                    <th style={{ padding: "12px 14px", fontWeight: 700 }}>Category</th>
                    <th style={{ padding: "12px 14px", fontWeight: 700 }}>Rx / OTC</th>
                    <th style={{ padding: "12px 14px", fontWeight: 700 }}>Total Stock</th>
                    <th style={{ padding: "12px 14px", fontWeight: 700 }}>Price</th>
                    <th style={{ padding: "12px 14px", fontWeight: 700 }}>Nearest Expiry</th>
                    <th style={{ padding: "12px 14px", fontWeight: 700, textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {medicines.map((m) => (
                    <tr key={m.id} style={{ borderTop: "1px solid #f1f5f9" }}>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 700, color: "#0f172a" }}>
                          {m.brand_name}{" "}
                          {m.dosage_strength && (
                            <span style={{ fontSize: 11.5, fontWeight: 600, color: "#64748b" }}>({m.dosage_strength})</span>
                          )}
                        </div>
                        <div style={{ fontSize: 11.5, color: "#64748b" }}>
                          {m.sku} {m.manufacturer ? `• ${m.manufacturer}` : ""}
                        </div>
                      </td>
                      <td style={{ padding: "12px 14px", color: "#334155" }}>{m.generic_name || "—"}</td>
                      <td style={{ padding: "12px 14px", color: "#475569" }}>{m.category_label}</td>
                      <td style={{ padding: "12px 14px" }}>
                        {m.requires_prescription ? (
                          <span style={{ fontSize: 11, fontWeight: 800, background: "#fdf4ff", color: "#86198f", border: `1px solid ${ACCENT}`, padding: "2px 8px", borderRadius: 999 }}>
                            Rx Required
                          </span>
                        ) : (
                          <span style={{ fontSize: 11, fontWeight: 700, background: "#ecfdf5", color: "#047857", padding: "2px 8px", borderRadius: 999 }}>
                            OTC
                          </span>
                        )}
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <span style={{ fontWeight: 800, color: m.is_low_stock ? "#b91c1c" : "#0f172a" }}>
                            {m.total_stock}
                          </span>
                          {m.is_low_stock && (
                            <span style={{ fontSize: 10, fontWeight: 800, background: "#fef2f2", color: "#b91c1c", border: "1px solid #fecaca", padding: "1px 6px", borderRadius: 999 }}>
                              LOW
                            </span>
                          )}
                        </div>
                      </td>
                      <td style={{ padding: "12px 14px", fontWeight: 700 }}>{formatMoney(m.unit_price)}</td>
                      <td style={{ padding: "12px 14px" }}>
                        {m.nearest_expiry ? (
                          <span
                            style={{
                              fontSize: 12,
                              fontWeight: 700,
                              padding: "2px 8px",
                              borderRadius: 8,
                              background: m.is_expired ? "#fef2f2" : m.expiring_soon ? "#fffbeb" : "#f8fafc",
                              color: m.is_expired ? "#b91c1c" : m.expiring_soon ? "#b45309" : "#334155",
                            }}
                          >
                            {m.nearest_expiry}
                          </span>
                        ) : (
                          <span style={{ color: "#94a3b8" }}>No stock</span>
                        )}
                      </td>
                      <td style={{ padding: "12px 14px", textAlign: "right" }}>
                        <div style={{ display: "inline-flex", gap: 5, flexWrap: "wrap", justifyContent: "flex-end" }}>
                          <button
                            type="button"
                            onClick={() => openAddBatch(m)}
                            style={{ border: `1px solid ${ACCENT}`, background: "#fdf4ff", color: "#86198f", borderRadius: 7, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                          >
                            + Add Batch
                          </button>
                          <button
                            type="button"
                            onClick={() => openViewBatches(m)}
                            style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#0f172a", borderRadius: 7, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                          >
                            Batches ({m.batches_count})
                          </button>
                          <button
                            type="button"
                            onClick={() => openEditMed(m)}
                            style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#334155", borderRadius: 7, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteMed(m)}
                            style={{ border: "1px solid #fecaca", background: "#fff", color: "#b91c1c", borderRadius: 7, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                          >
                            Delete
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

      {/* ADD / EDIT MEDICINE MODAL */}
      {showMedModal && (
        <div onClick={() => { setShowMedModal(false); setEditingMed(null); }} style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.48)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}>
          <form onClick={(e) => e.stopPropagation()} onSubmit={handleSaveMedicine} style={{ width: "100%", maxWidth: 520, background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 12 }}>
            <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>
              {editingMed ? `✏️ Edit Medicine (${editingMed.sku})` : "💊 Add New Medicine"}
            </h3>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <input required placeholder="Brand Name * (e.g. Panadol 500mg)" value={medForm.brand_name} onChange={(e) => setMedForm({ ...medForm, brand_name: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <input placeholder="Generic / Salt (e.g. Paracetamol)" value={medForm.generic_name} onChange={(e) => setMedForm({ ...medForm, generic_name: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
              <input placeholder="SKU (auto if blank)" value={medForm.sku} onChange={(e) => setMedForm({ ...medForm, sku: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <select value={medForm.category} onChange={(e) => setMedForm({ ...medForm, category: e.target.value })} style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13, background: "#fff" }}>
                {CATEGORIES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select>
              <input placeholder="Strength (500mg)" value={medForm.dosage_strength} onChange={(e) => setMedForm({ ...medForm, dosage_strength: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1.5fr 1fr 1fr", gap: 10 }}>
              <input placeholder="Manufacturer (e.g. GSK)" value={medForm.manufacturer} onChange={(e) => setMedForm({ ...medForm, manufacturer: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <input type="number" min="0" step="1" placeholder={`Unit Price (${currLabel})`} value={medForm.unit_price} onChange={(e) => setMedForm({ ...medForm, unit_price: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <input type="number" min="0" placeholder="Reorder Level" value={medForm.reorder_level} onChange={(e) => setMedForm({ ...medForm, reorder_level: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            </div>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 600 }}>
              <input type="checkbox" checked={medForm.requires_prescription} onChange={(e) => setMedForm({ ...medForm, requires_prescription: e.target.checked })} />
              Requires Doctor Prescription (Rx)
            </label>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" onClick={() => { setShowMedModal(false); setEditingMed(null); }} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 9, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}>Cancel</button>
              <button type="submit" disabled={saving} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 9, padding: "8px 16px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}>
                {saving ? "Saving..." : editingMed ? "Save Changes" : "Add Medicine"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ADD STOCK BATCH MODAL */}
      {batchModalMed && (
        <div onClick={() => setBatchModalMed(null)} style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.48)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}>
          <form onClick={(e) => e.stopPropagation()} onSubmit={handleAddBatch} style={{ width: "100%", maxWidth: 480, background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 12 }}>
            <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>📦 Add Stock Batch — {batchModalMed.brand_name}</h3>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <input required placeholder="Batch Number * (e.g. PAN-26D)" value={batchForm.batch_number} onChange={(e) => setBatchForm({ ...batchForm, batch_number: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <input required type="date" title="Expiry Date *" value={batchForm.expiry_date} onChange={(e) => setBatchForm({ ...batchForm, expiry_date: e.target.value })} style={{ padding: "8px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
              <input required type="number" min="1" placeholder="Quantity *" value={batchForm.quantity_available} onChange={(e) => setBatchForm({ ...batchForm, quantity_available: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <input type="number" min="0" step="1" placeholder={`Cost (${currLabel})`} value={batchForm.cost_price} onChange={(e) => setBatchForm({ ...batchForm, cost_price: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <input type="number" min="0" step="1" placeholder={`Retail (${currLabel})`} value={batchForm.retail_price} onChange={(e) => setBatchForm({ ...batchForm, retail_price: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            </div>
            <input placeholder="Supplier / Distributor Name" value={batchForm.supplier_name} onChange={(e) => setBatchForm({ ...batchForm, supplier_name: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" onClick={() => setBatchModalMed(null)} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 9, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}>Cancel</button>
              <button type="submit" disabled={saving} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 9, padding: "8px 16px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}>
                {saving ? "Adding..." : "Add Batch"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* VIEW & ADJUST BATCHES DRAWER */}
      {viewBatchesMed && (
        <div onClick={() => setViewBatchesMed(null)} style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.48)", zIndex: 1000, display: "flex", justifyContent: "flex-end" }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: "100%", maxWidth: 560, height: "100%", background: "#fff", padding: 22, overflowY: "auto", display: "grid", alignContent: "start", gap: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 18, fontWeight: 800 }}>{viewBatchesMed.brand_name}</h3>
                <div style={{ fontSize: 12.5, color: "#64748b", marginTop: 3 }}>
                  {viewBatchesMed.generic_name || "—"} • SKU: {viewBatchesMed.sku} • Total Stock: <strong>{viewBatchesMed.total_stock}</strong>
                </div>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button type="button" onClick={() => openAddBatch(viewBatchesMed)} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 8, padding: "6px 12px", fontSize: 12, fontWeight: 800, cursor: "pointer" }}>
                  + Add Batch
                </button>
                <button type="button" onClick={() => setViewBatchesMed(null)} style={{ border: "1px solid #e2e8f0", background: "#fff", borderRadius: 8, padding: "5px 10px", cursor: "pointer" }}>✕</button>
              </div>
            </div>

            {batchesLoading ? (
              <div style={{ padding: 28, textAlign: "center", color: "#64748b" }}>Loading stock batches...</div>
            ) : (viewBatchesMed.batches || []).length === 0 ? (
              <div style={{ padding: 28, textAlign: "center", color: "#94a3b8", fontSize: 13 }}>No batches recorded for this medicine yet.</div>
            ) : (
              <div style={{ display: "grid", gap: 10 }}>
                {viewBatchesMed.batches.map((b) => (
                  <div key={b.id} style={{ border: `1px solid ${b.is_expired ? "#fecaca" : b.expiring_soon ? "#fde047" : "#e2e8f0"}`, background: b.is_expired ? "#fef2f2" : b.expiring_soon ? "#fefce8" : "#f8fafc", borderRadius: 12, padding: 12, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
                    <div>
                      <div style={{ fontWeight: 800, fontSize: 13.5, color: "#0f172a" }}>
                        Batch {b.batch_number}{" "}
                        {b.is_expired && <span style={{ fontSize: 10.5, color: "#b91c1c" }}>(EXPIRED)</span>}
                        {!b.is_expired && b.expiring_soon && <span style={{ fontSize: 10.5, color: "#b45309" }}>(EXPIRING SOON)</span>}
                      </div>
                      <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>
                        Expiry: <strong>{b.expiry_date}</strong> • Cost: {formatMoney(b.cost_price)} • Retail: {formatMoney(b.retail_price)}
                      </div>
                      {b.supplier_name && <div style={{ fontSize: 11.5, color: "#64748b" }}>Supplier: {b.supplier_name}</div>}
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <button type="button" onClick={() => handleAdjustBatchQty(b, -1)} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, width: 26, height: 26, fontWeight: 800, cursor: "pointer" }}>−</button>
                      <span style={{ minWidth: 32, textAlign: "center", fontWeight: 800, fontSize: 14 }}>{b.quantity_available}</span>
                      <button type="button" onClick={() => handleAdjustBatchQty(b, 1)} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, width: 26, height: 26, fontWeight: 800, cursor: "pointer" }}>+</button>
                      <button type="button" onClick={() => handleDeleteBatch(b)} style={{ border: "1px solid #fecaca", background: "#fff", color: "#b91c1c", borderRadius: 6, padding: "4px 7px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}>✕</button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </Layout>
  );
}
