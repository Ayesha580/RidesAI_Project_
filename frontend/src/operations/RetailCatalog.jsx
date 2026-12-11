import { Fragment, useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { retailApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const CATEGORY_OPTIONS = [
  { key: "all", label: "All Categories" },
  { key: "apparel", label: "Apparel & Fashion" },
  { key: "electronics", label: "Electronics & Gadgets" },
  { key: "footwear", label: "Footwear" },
  { key: "accessories", label: "Accessories" },
  { key: "home_living", label: "Home & Living" },
  { key: "other", label: "Other" },
];

const EMPTY_FORM = {
  sku: "",
  name: "",
  brand: "",
  category: "apparel",
  description: "",
  cost_price: "",
  selling_price: "",
  tax_percent: "0",
  stock_qty: "0",
  low_stock_threshold: "5",
  barcode: "",
  has_variants: false,
  variants: [],
};

export default function RetailCatalog({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [products, setProducts] = useState([]);
  const [summary, setSummary] = useState({
    total_skus: 0,
    total_stock_units: 0,
    low_stock_count: 0,
    out_of_stock_count: 0,
    catalog_retail_value: 0,
  });
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [lowStockOnly, setLowStockOnly] = useState(false);
  const [expandedIds, setExpandedIds] = useState({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  const [showModal, setShowModal] = useState(false);
  const [editingProd, setEditingProd] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [modalError, setModalError] = useState("");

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
      if (lowStockOnly) params.low_stock = "true";
      if (search.trim()) params.search = search.trim();
      const { data } = await retailApi.listProducts(params);
      setProducts(data?.results || []);
      if (data?.summary) setSummary(data.summary);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load retail product catalog.");
    } finally {
      setLoading(false);
    }
  }, [category, lowStockOnly, search]);

  useEffect(() => {
    loadProducts();
  }, [loadProducts]);

  const toggleExpand = (id) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleQuickAdjust = async (productId, delta, variantId = null) => {
    try {
      await retailApi.updateProduct(productId, {
        stock_delta: delta,
        ...(variantId ? { variant_id: variantId } : {}),
      });
      await loadProducts();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not adjust stock.");
    }
  };

  const openAddModal = () => {
    setEditingProd(null);
    setModalError("");
    setForm(EMPTY_FORM);
    setShowModal(true);
  };

  const openEditModal = (prod) => {
    setEditingProd(prod);
    setModalError("");
    setForm({
      sku: prod.sku || "",
      name: prod.name || "",
      brand: prod.brand || "",
      category: prod.category || "other",
      description: prod.description || "",
      cost_price: String(prod.cost_price ?? ""),
      selling_price: String(prod.selling_price ?? ""),
      tax_percent: String(prod.tax_percent ?? "0"),
      stock_qty: String(prod.stock_qty ?? "0"),
      low_stock_threshold: String(prod.low_stock_threshold ?? "5"),
      barcode: prod.barcode || "",
      has_variants: Boolean(prod.has_variants),
      variants: (prod.variants || []).map((v) => ({
        id: v.id,
        variant_sku: v.variant_sku || "",
        size: v.size || "",
        color: v.color || "",
        spec_label: v.spec_label || "",
        price_override: v.price_override ?? "",
        stock_qty: String(v.stock_qty ?? 0),
      })),
    });
    setShowModal(true);
  };

  const addVariantRow = () => {
    setForm((prev) => ({
      ...prev,
      has_variants: true,
      variants: [
        ...prev.variants,
        { variant_sku: "", size: "", color: "", spec_label: "", price_override: "", stock_qty: "0" },
      ],
    }));
  };

  const updateVariantRow = (idx, key, val) => {
    setForm((prev) => {
      const next = [...prev.variants];
      next[idx] = { ...next[idx], [key]: val };
      return { ...prev, variants: next };
    });
  };

  const removeVariantRow = (idx) => {
    setForm((prev) => {
      const next = prev.variants.filter((_, i) => i !== idx);
      return { ...prev, variants: next, has_variants: next.length > 0 };
    });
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
        description: form.description.trim(),
        cost_price: form.cost_price !== "" ? Number(form.cost_price) : 0,
        selling_price: form.selling_price !== "" ? Number(form.selling_price) : 0,
        tax_percent: form.tax_percent !== "" ? Number(form.tax_percent) : 0,
        stock_qty: form.stock_qty !== "" ? Number(form.stock_qty) : 0,
        low_stock_threshold: form.low_stock_threshold !== "" ? Number(form.low_stock_threshold) : 5,
        barcode: form.barcode.trim(),
        has_variants: Boolean(form.has_variants && form.variants.length > 0),
        variants: form.has_variants
          ? form.variants.map((v) => ({
              ...(v.id ? { id: v.id } : {}),
              variant_sku: v.variant_sku.trim(),
              size: v.size.trim(),
              color: v.color.trim(),
              spec_label: v.spec_label.trim(),
              price_override: v.price_override !== "" ? Number(v.price_override) : null,
              stock_qty: v.stock_qty !== "" ? Number(v.stock_qty) : 0,
            }))
          : [],
      };
      if (editingProd) {
        await retailApi.updateProduct(editingProd.id, payload);
        showToast(`Updated ${payload.name}.`);
      } else {
        const { data } = await retailApi.createProduct(payload);
        showToast(`Added ${data.name} (${data.sku}).`);
      }
      setShowModal(false);
      await loadProducts();
    } catch (err) {
      const d = err?.response?.data;
      setModalError(d?.detail || d?.sku || d?.name || "Could not save product.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (prod) => {
    if (!window.confirm(`Archive product ${prod.name} (${prod.sku})?`)) return;
    try {
      await retailApi.deleteProduct(prod.id);
      showToast(`Archived ${prod.name}.`);
      await loadProducts();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not remove product.");
    }
  };

  const kpiCards = [
    { label: "Total SKUs", value: summary.total_skus || 0, color: "#0f172a" },
    { label: "Total Stock Units", value: summary.total_stock_units || 0, color: "#86198f" },
    { label: "Low-Stock Alerts", value: summary.low_stock_count || 0, color: summary.low_stock_count > 0 ? "#b45309" : "#047857" },
    { label: "Catalog Retail Value", value: formatMoney(summary.catalog_retail_value), color: "#047857" },
  ];

  return (
    <Layout
      title="Retail Products & Variants Inventory"
      subtitle="Manage SKUs, sizes/colors/specs, pricing, tax rates, and live warehouse/shelf stock."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 16 }}>
        {/* KPI Strip */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 12 }}>
          {kpiCards.map((k) => (
            <div
              key={k.label}
              style={{
                background: "#fff",
                border: "1px solid #e2e8f0",
                borderRadius: 14,
                padding: "14px 18px",
                boxShadow: "0 1px 3px rgba(15, 23, 42, 0.04)",
              }}
            >
              <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>{k.label}</div>
              <div style={{ fontSize: 22, fontWeight: 800, color: k.color, marginTop: 6 }}>{k.value}</div>
            </div>
          ))}
        </div>

        {/* Filter & Search Bar */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e2e8f0",
            borderRadius: 14,
            padding: "12px 16px",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
          }}
        >
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", flex: "1 1 540px" }}>
            <input
              type="text"
              placeholder="Search SKU, name, brand, barcode, or variant..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ flex: "1 1 230px", padding: "8px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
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
            <button
              type="button"
              onClick={() => setLowStockOnly((v) => !v)}
              style={{
                border: lowStockOnly ? `1.5px solid ${ACCENT}` : "1px solid #cbd5e1",
                background: lowStockOnly ? "#fdf4ff" : "#fff",
                color: lowStockOnly ? "#86198f" : "#475569",
                borderRadius: 9,
                padding: "8px 12px",
                fontSize: 12.5,
                fontWeight: 700,
                cursor: "pointer",
              }}
            >
              🔔 Low Stock Only
            </button>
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
            + Add Product &amp; Variants
          </button>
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

        {/* Product & Variants Table */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
          {loading ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading catalog...</div>
          ) : products.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>
              No products match the current filters.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "10px 14px" }}>SKU / Product</th>
                    <th style={{ padding: "10px 14px" }}>Category</th>
                    <th style={{ padding: "10px 14px" }}>Cost / Sell Price</th>
                    <th style={{ padding: "10px 14px" }}>Tax</th>
                    <th style={{ padding: "10px 14px" }}>Stock &amp; Adjust</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {products.map((p) => {
                    const hasVars = p.variants && p.variants.length > 0;
                    const expanded = Boolean(expandedIds[p.id]);
                    const stockBadge = p.is_out_of_stock
                      ? { bg: "#fef2f2", color: "#b91c1c", label: "Out of Stock" }
                      : p.is_low_stock
                      ? { bg: "#fffbeb", color: "#b45309", label: "Low Stock" }
                      : { bg: "#ecfdf5", color: "#047857", label: "In Stock" };

                    return (
                      <Fragment key={p.id}>
                        <tr style={{ borderBottom: "1px solid #f1f5f9" }}>
                          <td style={{ padding: "12px 14px" }}>
                            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                              {hasVars && (
                                <button
                                  type="button"
                                  onClick={() => toggleExpand(p.id)}
                                  style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, width: 22, height: 22, fontSize: 11, fontWeight: 800, cursor: "pointer" }}
                                  title="Toggle Variants"
                                >
                                  {expanded ? "−" : "+"}
                                </button>
                              )}
                              <div>
                                <div style={{ fontWeight: 800, color: "#0f172a" }}>{p.name}</div>
                                <div style={{ fontSize: 11.5, color: "#64748b" }}>
                                  {p.sku}{p.brand ? ` • ${p.brand}` : ""}{hasVars ? ` • ${p.variants.length} variants` : ""}
                                </div>
                              </div>
                            </div>
                          </td>
                          <td style={{ padding: "12px 14px" }}>
                            <span style={{ fontSize: 11.5, fontWeight: 700, background: "#fdf4ff", color: "#86198f", border: "1px solid #f0abfc", borderRadius: 999, padding: "3px 9px" }}>
                              {p.category_label}
                            </span>
                          </td>
                          <td style={{ padding: "12px 14px" }}>
                            <div style={{ fontWeight: 800, color: "#0f172a" }}>{formatMoney(p.selling_price)}</div>
                            <div style={{ fontSize: 11, color: "#64748b" }}>Cost: {formatMoney(p.cost_price)}</div>
                          </td>
                          <td style={{ padding: "12px 14px", color: "#475569", fontWeight: 600 }}>
                            {Number(p.tax_percent || 0)}%
                          </td>
                          <td style={{ padding: "12px 14px" }}>
                            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                              <span style={{ fontWeight: 800, fontSize: 13.5, color: "#0f172a" }}>{p.effective_stock}</span>
                              <span style={{ fontSize: 10.5, fontWeight: 700, background: stockBadge.bg, color: stockBadge.color, padding: "2px 8px", borderRadius: 999 }}>
                                {stockBadge.label}
                              </span>
                              {!hasVars && (
                                <div style={{ display: "inline-flex", gap: 4 }}>
                                  <button
                                    type="button"
                                    onClick={() => handleQuickAdjust(p.id, -1)}
                                    style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, width: 24, height: 24, fontWeight: 800, cursor: "pointer" }}
                                  >
                                    −
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleQuickAdjust(p.id, 1)}
                                    style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, width: 24, height: 24, fontWeight: 800, cursor: "pointer" }}
                                  >
                                    +
                                  </button>
                                </div>
                              )}
                            </div>
                          </td>
                          <td style={{ padding: "12px 14px", textAlign: "right", whiteSpace: "nowrap" }}>
                            <div style={{ display: "inline-flex", gap: 6 }}>
                              <button
                                type="button"
                                onClick={() => openEditModal(p)}
                                style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#334155", borderRadius: 7, padding: "5px 10px", fontSize: 11.5, fontWeight: 700, cursor: "pointer" }}
                              >
                                Edit
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDelete(p)}
                                style={{ border: "1px solid #fecaca", background: "#fff", color: "#b91c1c", borderRadius: 7, padding: "5px 10px", fontSize: 11.5, fontWeight: 700, cursor: "pointer" }}
                              >
                                Archive
                              </button>
                            </div>
                          </td>
                        </tr>
                        {hasVars && expanded && p.variants.map((v) => (
                          <tr key={`var-${v.id}`} style={{ background: "#fdfaff", borderBottom: "1px solid #f1f5f9" }}>
                            <td colSpan={2} style={{ padding: "9px 14px 9px 48px" }}>
                              <span style={{ fontWeight: 700, color: "#240729" }}>{v.label}</span>
                              <span style={{ fontSize: 11, color: "#64748b", marginLeft: 8 }}>{v.variant_sku}</span>
                            </td>
                            <td style={{ padding: "9px 14px", fontWeight: 700, color: "#0f172a" }}>
                              {formatMoney(v.effective_price)}
                            </td>
                            <td style={{ padding: "9px 14px", color: "#94a3b8" }}>—</td>
                            <td style={{ padding: "9px 14px" }}>
                              <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                                <span style={{ fontWeight: 700, color: v.stock_qty <= p.low_stock_threshold ? "#b45309" : "#047857" }}>
                                  {v.stock_qty} units
                                </span>
                                <button
                                  type="button"
                                  onClick={() => handleQuickAdjust(p.id, -1, v.id)}
                                  style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, width: 22, height: 22, fontWeight: 800, cursor: "pointer" }}
                                >
                                  −
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleQuickAdjust(p.id, 1, v.id)}
                                  style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 6, width: 22, height: 22, fontWeight: 800, cursor: "pointer" }}
                                >
                                  +
                                </button>
                              </div>
                            </td>
                            <td />
                          </tr>
                        ))}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Add / Edit Product & Variants Modal */}
      {showModal && (
        <div
          onClick={() => setShowModal(false)}
          style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.5)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleSave}
            style={{ width: "100%", maxWidth: 660, maxHeight: "90vh", overflowY: "auto", background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 12 }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>
                {editingProd ? `Edit ${editingProd.name}` : "Add Retail Product & Variants"}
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
                placeholder="Product Name *"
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
              <input
                placeholder="Brand"
                value={form.brand}
                onChange={(e) => setForm({ ...form, brand: e.target.value })}
                style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                placeholder="Barcode (optional)"
                value={form.barcode}
                onChange={(e) => setForm({ ...form, barcode: e.target.value })}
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
                placeholder={`Selling Price ${currLabel} *`}
                value={form.selling_price}
                onChange={(e) => setForm({ ...form, selling_price: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                type="number"
                min="0"
                step="0.5"
                placeholder="Tax %"
                value={form.tax_percent}
                onChange={(e) => setForm({ ...form, tax_percent: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <input
                type="number"
                min="0"
                placeholder="Low Stock Alert"
                value={form.low_stock_threshold}
                onChange={(e) => setForm({ ...form, low_stock_threshold: e.target.value })}
                style={{ padding: "9px 10px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
            </div>

            {!form.has_variants && (
              <div>
                <label style={{ fontSize: 11.5, fontWeight: 700, color: "#475569", display: "block", marginBottom: 4 }}>
                  Initial / Current Stock Quantity
                </label>
                <input
                  type="number"
                  min="0"
                  value={form.stock_qty}
                  onChange={(e) => setForm({ ...form, stock_qty: e.target.value })}
                  style={{ width: "100%", padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
                />
              </div>
            )}

            {/* Variants Section */}
            <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 12, padding: 12, display: "grid", gap: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <label style={{ fontSize: 12.5, fontWeight: 800, display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={form.has_variants}
                    onChange={(e) => {
                      const checked = e.target.checked;
                      setForm((prev) => ({
                        ...prev,
                        has_variants: checked,
                        variants: checked && prev.variants.length === 0
                          ? [{ variant_sku: "", size: "", color: "", spec_label: "", price_override: "", stock_qty: "0" }]
                          : prev.variants,
                      }));
                    }}
                  />
                  Product has Size / Color / Spec Variants
                </label>
                <button
                  type="button"
                  onClick={addVariantRow}
                  style={{ border: `1px solid ${ACCENT}`, background: "#fdf4ff", color: "#86198f", borderRadius: 7, padding: "4px 10px", fontSize: 11.5, fontWeight: 800, cursor: "pointer" }}
                >
                  + Add Variant
                </button>
              </div>

              {form.has_variants && form.variants.map((v, idx) => (
                <div key={idx} style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr 1fr 80px 30px", gap: 6, alignItems: "center" }}>
                  <input
                    placeholder="Size (M, 42)"
                    value={v.size}
                    onChange={(e) => updateVariantRow(idx, "size", e.target.value)}
                    style={{ padding: "7px 8px", borderRadius: 7, border: "1px solid #cbd5e1", fontSize: 12 }}
                  />
                  <input
                    placeholder="Color (Black)"
                    value={v.color}
                    onChange={(e) => updateVariantRow(idx, "color", e.target.value)}
                    style={{ padding: "7px 8px", borderRadius: 7, border: "1px solid #cbd5e1", fontSize: 12 }}
                  />
                  <input
                    placeholder="Spec (128GB)"
                    value={v.spec_label}
                    onChange={(e) => updateVariantRow(idx, "spec_label", e.target.value)}
                    style={{ padding: "7px 8px", borderRadius: 7, border: "1px solid #cbd5e1", fontSize: 12 }}
                  />
                  <input
                    type="number"
                    min="0"
                    placeholder="Price override"
                    value={v.price_override}
                    onChange={(e) => updateVariantRow(idx, "price_override", e.target.value)}
                    style={{ padding: "7px 8px", borderRadius: 7, border: "1px solid #cbd5e1", fontSize: 12 }}
                  />
                  <input
                    type="number"
                    min="0"
                    placeholder="Qty"
                    value={v.stock_qty}
                    onChange={(e) => updateVariantRow(idx, "stock_qty", e.target.value)}
                    style={{ padding: "7px 8px", borderRadius: 7, border: "1px solid #cbd5e1", fontSize: 12 }}
                  />
                  <button
                    type="button"
                    onClick={() => removeVariantRow(idx)}
                    style={{ border: "none", background: "transparent", color: "#b91c1c", fontWeight: 800, cursor: "pointer" }}
                  >
                    ✕
                  </button>
                </div>
              ))}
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
                {saving ? "Saving..." : editingProd ? "Save Changes" : "Create Product"}
              </button>
            </div>
          </form>
        </div>
      )}
    </Layout>
  );
}
