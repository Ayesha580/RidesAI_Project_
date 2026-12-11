import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { groceryApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const CATEGORY_OPTIONS = [
  { key: "all", label: "All Categories" },
  { key: "produce", label: "Fresh Produce" },
  { key: "dairy_eggs", label: "Dairy & Eggs" },
  { key: "meat_poultry", label: "Meat & Poultry" },
  { key: "bakery", label: "Bakery" },
  { key: "pantry_staples", label: "Pantry Staples" },
  { key: "beverages", label: "Beverages" },
  { key: "frozen", label: "Frozen" },
  { key: "household", label: "Household & Care" },
  { key: "other", label: "Other" },
];

const UNIT_OPTIONS = ["kg", "g", "liter", "ml", "pack", "dozen", "piece"];

const ALERT_FILTERS = [
  { key: "all", label: "All Items" },
  { key: "low_stock", label: "Low Stock" },
  { key: "expiring_soon", label: "Expiring Soon (≤7d)" },
  { key: "perishable", label: "Perishables" },
];

const EMPTY_FORM = {
  sku: "",
  name: "",
  brand: "",
  category: "produce",
  unit: "kg",
  cost_price: "",
  selling_price: "",
  stock_qty: "0",
  low_stock_threshold: "5",
  is_perishable: false,
  expiry_date: "",
  aisle_location: "",
  barcode: "",
};

function formatQty(q, unit) {
  const num = Number(q || 0);
  const formatted = Number.isInteger(num) ? String(num) : num.toFixed(2).replace(/\.?0+$/, "");
  return `${formatted} ${unit || ""}`.trim();
}

export default function GroceryInventory({ staff = false, defaultAlertFilter = "all" }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [items, setItems] = useState([]);
  const [summary, setSummary] = useState({
    total_items: 0,
    low_stock_count: 0,
    expiring_soon_count: 0,
    expired_count: 0,
    inventory_value: 0,
  });
  const [alertFilter, setAlertFilter] = useState(defaultAlertFilter || "all");
  const [category, setCategory] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  const [showModal, setShowModal] = useState(false);
  const [editingItem, setEditingItem] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [modalError, setModalError] = useState("");

  useEffect(() => {
    setAlertFilter(defaultAlertFilter || "all");
  }, [defaultAlertFilter]);

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(""), 3200);
  };

  const loadProducts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = {};
      if (category !== "all") params.category = category;
      if (alertFilter === "low_stock") params.low_stock = "1";
      if (alertFilter === "expiring_soon") params.expiring_soon = "1";
      if (alertFilter === "perishable") params.perishable = "1";
      if (search.trim()) params.search = search.trim();
      const { data } = await groceryApi.listProducts(params);
      setItems(data?.results || []);
      if (data?.summary) setSummary(data.summary);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load grocery inventory.");
    } finally {
      setLoading(false);
    }
  }, [category, alertFilter, search]);

  useEffect(() => {
    loadProducts();
  }, [loadProducts]);

  const handleQuickAdjust = async (item, delta) => {
    try {
      await groceryApi.updateProduct(item.id, { stock_delta: delta });
      await loadProducts();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not adjust stock.");
    }
  };

  const openAddModal = () => {
    setEditingItem(null);
    setModalError("");
    setForm(EMPTY_FORM);
    setShowModal(true);
  };

  const openEditModal = (item) => {
    setEditingItem(item);
    setModalError("");
    setForm({
      sku: item.sku || "",
      name: item.name || "",
      brand: item.brand || "",
      category: item.category || "other",
      unit: item.unit || "piece",
      cost_price: String(item.cost_price ?? ""),
      selling_price: String(item.selling_price ?? ""),
      stock_qty: String(item.stock_qty ?? "0"),
      low_stock_threshold: String(item.low_stock_threshold ?? "5"),
      is_perishable: Boolean(item.is_perishable),
      expiry_date: item.expiry_date || "",
      aisle_location: item.aisle_location || "",
      barcode: item.barcode || "",
    });
    setShowModal(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setModalError("");
    try {
      const payload = {
        sku: form.sku.trim(),
        name: form.name.trim(),
        brand: form.brand.trim(),
        category: form.category,
        unit: form.unit,
        cost_price: form.cost_price !== "" ? Number(form.cost_price) : 0,
        selling_price: form.selling_price !== "" ? Number(form.selling_price) : 0,
        stock_qty: form.stock_qty !== "" ? Number(form.stock_qty) : 0,
        low_stock_threshold: form.low_stock_threshold !== "" ? Number(form.low_stock_threshold) : 5,
        is_perishable: Boolean(form.is_perishable),
        expiry_date: form.is_perishable && form.expiry_date ? form.expiry_date : null,
        aisle_location: form.aisle_location.trim(),
        barcode: form.barcode.trim(),
      };
      if (editingItem) {
        await groceryApi.updateProduct(editingItem.id, payload);
        showToast(`Updated ${payload.name}.`);
      } else {
        const { data } = await groceryApi.createProduct(payload);
        showToast(`Added ${data.name} (${data.sku}).`);
      }
      setShowModal(false);
      await loadProducts();
    } catch (err) {
      const d = err?.response?.data;
      setModalError(d?.detail || d?.sku || d?.name || "Could not save grocery item.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (item) => {
    if (!window.confirm(`Archive ${item.name} (${item.sku})?`)) return;
    try {
      await groceryApi.deleteProduct(item.id);
      showToast(`Archived ${item.name}.`);
      await loadProducts();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not archive item.");
    }
  };

  const kpiCards = [
    { label: "Total Items", value: summary.total_items || 0, color: "#0f172a" },
    { label: "Low-Stock Alerts", value: summary.low_stock_count || 0, color: summary.low_stock_count > 0 ? "#b45309" : "#047857" },
    { label: "Expiring Soon (≤7d)", value: summary.expiring_soon_count || 0, color: summary.expiring_soon_count > 0 ? "#dc2626" : "#047857" },
    { label: "Inventory Value", value: formatMoney(summary.inventory_value), color: "#86198f" },
  ];

  return (
    <Layout
      title="Grocery Inventory & Perishables"
      subtitle="Manage weight/unit stock (kg, liter, pack, dozen), perishable expiry countdowns, aisles, and restock alerts."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 16 }}>
        {/* KPI Strip */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 12 }}>
          {kpiCards.map((k) => (
            <div key={k.label} style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 18px" }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>{k.label}</div>
              <div style={{ fontSize: 22, fontWeight: 800, color: k.color, marginTop: 6 }}>{k.value}</div>
            </div>
          ))}
        </div>

        {/* Alert Pills + Category + Search + CTA */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "12px 16px", display: "grid", gap: 10 }}>
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {ALERT_FILTERS.map((f) => {
                const active = alertFilter === f.key;
                return (
                  <button
                    key={f.key}
                    type="button"
                    onClick={() => setAlertFilter(f.key)}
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

            <button
              type="button"
              onClick={openAddModal}
              style={{
                border: "none",
                background: ACCENT,
                color: "#240729",
                borderRadius: 10,
                padding: "9px 16px",
                fontSize: 13,
                fontWeight: 800,
                cursor: "pointer",
                boxShadow: "0 4px 12px rgba(255, 119, 255, 0.28)",
              }}
            >
              + Add Grocery Item
            </button>
          </div>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              type="text"
              placeholder="Search name, SKU, brand, aisle, barcode..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ flex: "1 1 240px", padding: "8px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
            />
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              style={{ padding: "8px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13, background: "#fff" }}
            >
              {CATEGORY_OPTIONS.map((c) => (
                <option key={c.key} value={c.key}>{c.label}</option>
              ))}
            </select>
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

        {/* Inventory Table */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
          {loading ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading grocery items...</div>
          ) : items.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>No grocery items match this filter.</div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "10px 14px" }}>Item / SKU</th>
                    <th style={{ padding: "10px 14px" }}>Category / Aisle</th>
                    <th style={{ padding: "10px 14px" }}>Price / Unit</th>
                    <th style={{ padding: "10px 14px" }}>Stock &amp; Quick Restock</th>
                    <th style={{ padding: "10px 14px" }}>Expiry</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((it) => {
                    const stepDelta = it.unit === "kg" || it.unit === "liter" ? 0.5 : 1;
                    const stockBadge = it.is_out_of_stock
                      ? { bg: "#fef2f2", color: "#b91c1c", label: "Out of Stock" }
                      : it.is_low_stock
                      ? { bg: "#fffbeb", color: "#b45309", label: "Low Stock" }
                      : { bg: "#ecfdf5", color: "#047857", label: "In Stock" };

                    let expBadge = { bg: "#f1f5f9", color: "#475569", label: "Non-Perishable" };
                    if (it.is_perishable) {
                      if (it.is_expired) {
                        expBadge = { bg: "#fef2f2", color: "#b91c1c", label: `Expired (${it.expiry_date})` };
                      } else if (it.is_expiring_soon) {
                        expBadge = { bg: "#fffbeb", color: "#b45309", label: `Exp in ${it.days_until_expiry}d` };
                      } else if (it.expiry_date) {
                        expBadge = { bg: "#ecfdf5", color: "#047857", label: `Fresh (${it.days_until_expiry}d)` };
                      } else {
                        expBadge = { bg: "#fdf4ff", color: "#86198f", label: "Perishable" };
                      }
                    }

                    return (
                      <tr key={it.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 800, color: "#0f172a" }}>{it.name}</div>
                          <div style={{ fontSize: 11.5, color: "#64748b" }}>
                            {it.sku}{it.brand ? ` • ${it.brand}` : ""}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <span style={{ fontSize: 11.5, fontWeight: 700, background: "#fdf4ff", color: "#86198f", borderRadius: 999, padding: "2px 8px" }}>
                            {it.category_label}
                          </span>
                          {it.aisle_location && (
                            <div style={{ fontSize: 11, color: "#64748b", marginTop: 3 }}>{it.aisle_location}</div>
                          )}
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 800, color: "#0f172a" }}>
                            {formatMoney(it.selling_price)} <span style={{ fontWeight: 600, fontSize: 11.5, color: "#64748b" }}>/ {it.unit}</span>
                          </div>
                          <div style={{ fontSize: 11, color: "#64748b" }}>Cost: {formatMoney(it.cost_price)}</div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ display: "flex", alignItems: "center", gap: 7, flexWrap: "wrap" }}>
                            <span style={{ fontWeight: 800, fontSize: 13.5, color: "#0f172a" }}>
                              {formatQty(it.stock_qty, it.unit)}
                            </span>
                            <span style={{ fontSize: 10.5, fontWeight: 700, background: stockBadge.bg, color: stockBadge.color, padding: "2px 8px", borderRadius: 999 }}>
                              {stockBadge.label}
                            </span>
                            <div style={{ display: "inline-flex", gap: 4 }}>
                              <button
                                type="button"
                                onClick={() => handleQuickAdjust(it, -stepDelta)}
                                style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, padding: "2px 7px", fontSize: 11, fontWeight: 800, cursor: "pointer" }}
                              >
                                −{stepDelta}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleQuickAdjust(it, stepDelta)}
                                style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, padding: "2px 7px", fontSize: 11, fontWeight: 800, cursor: "pointer" }}
                              >
                                +{stepDelta}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleQuickAdjust(it, 5)}
                                style={{ border: "1px solid #f0abfc", background: "#fdf4ff", color: "#86198f", borderRadius: 6, padding: "2px 7px", fontSize: 11, fontWeight: 800, cursor: "pointer" }}
                              >
                                +5
                              </button>
                            </div>
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <span style={{ fontSize: 11, fontWeight: 700, background: expBadge.bg, color: expBadge.color, padding: "3px 9px", borderRadius: 999 }}>
                            {expBadge.label}
                          </span>
                        </td>
                        <td style={{ padding: "12px 14px", textAlign: "right", whiteSpace: "nowrap" }}>
                          <div style={{ display: "inline-flex", gap: 6 }}>
                            <button
                              type="button"
                              onClick={() => openEditModal(it)}
                              style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#334155", borderRadius: 7, padding: "5px 10px", fontSize: 11.5, fontWeight: 700, cursor: "pointer" }}
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDelete(it)}
                              style={{ border: "1px solid #fecaca", background: "#fff", color: "#b91c1c", borderRadius: 7, padding: "5px 10px", fontSize: 11.5, fontWeight: 700, cursor: "pointer" }}
                            >
                              Archive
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

      {/* Add / Edit Grocery Item Modal */}
      {showModal && (
        <div
          onClick={() => setShowModal(false)}
          style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.5)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleSave}
            style={{ width: "100%", maxWidth: 560, maxHeight: "90vh", overflowY: "auto", background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 12 }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>
                {editingItem ? `Edit ${editingItem.name}` : "Add Grocery Item"}
              </h3>
              <button type="button" onClick={() => setShowModal(false)} style={{ border: "none", background: "transparent", fontSize: 18, cursor: "pointer" }}>
                ✕
              </button>
            </div>

            {modalError && (
              <div style={{ background: "#fef2f2", border: "1px solid #fecaca", color: "#991b1b", borderRadius: 9, padding: "8px 12px", fontSize: 12.5, fontWeight: 600 }}>
                ⚠️ {modalError}
              </div>
            )}

            <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 10 }}>
              <input
                required
                placeholder="Item Name *"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                placeholder="SKU (auto if blank)"
                value={form.sku}
                onChange={(e) => setForm({ ...form, sku: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
              <select
                value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13, background: "#fff" }}
              >
                {CATEGORY_OPTIONS.filter((c) => c.key !== "all").map((c) => (
                  <option key={c.key} value={c.key}>{c.label}</option>
                ))}
              </select>
              <select
                value={form.unit}
                onChange={(e) => setForm({ ...form, unit: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13, background: "#fff" }}
              >
                {UNIT_OPTIONS.map((u) => (
                  <option key={u} value={u}>Unit: {u}</option>
                ))}
              </select>
              <input
                placeholder="Brand"
                value={form.brand}
                onChange={(e) => setForm({ ...form, brand: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr 1fr", gap: 10 }}>
              <input
                type="number"
                min="0"
                step="1"
                placeholder={`Cost ${currLabel}`}
                value={form.cost_price}
                onChange={(e) => setForm({ ...form, cost_price: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                required
                type="number"
                min="0"
                step="1"
                placeholder="Sell Price *"
                value={form.selling_price}
                onChange={(e) => setForm({ ...form, selling_price: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                type="number"
                min="0"
                step="0.001"
                placeholder="Stock Qty"
                value={form.stock_qty}
                onChange={(e) => setForm({ ...form, stock_qty: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                type="number"
                min="0"
                step="0.5"
                placeholder="Low Alert"
                value={form.low_stock_threshold}
                onChange={(e) => setForm({ ...form, low_stock_threshold: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <input
                placeholder="Aisle Location (e.g. Chiller 2)"
                value={form.aisle_location}
                onChange={(e) => setForm({ ...form, aisle_location: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                placeholder="Barcode"
                value={form.barcode}
                onChange={(e) => setForm({ ...form, barcode: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
            </div>

            <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 11, padding: 12, display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 700, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={form.is_perishable}
                  onChange={(e) => setForm({ ...form, is_perishable: e.target.checked })}
                />
                Perishable Item (Track Expiry Date)
              </label>
              {form.is_perishable && (
                <input
                  type="date"
                  value={form.expiry_date}
                  onChange={(e) => setForm({ ...form, expiry_date: e.target.value })}
                  style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 13 }}
                />
              )}
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button
                type="button"
                onClick={() => setShowModal(false)}
                style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 9, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 9, padding: "8px 18px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}
              >
                {saving ? "Saving..." : editingItem ? "Save Changes" : "Add Item"}
              </button>
            </div>
          </form>
        </div>
      )}
    </Layout>
  );
}
