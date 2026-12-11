import { useCallback, useEffect, useMemo, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { retailApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const STATUS_TABS = [
  { key: "all", label: "All Orders" },
  { key: "pending", label: "Pending" },
  { key: "confirmed", label: "Confirmed" },
  { key: "packed", label: "Packed" },
  { key: "dispatched", label: "Dispatched" },
  { key: "delivered", label: "Delivered" },
  { key: "returned", label: "Returned" },
  { key: "cancelled", label: "Cancelled" },
];

const STATUS_BADGES = {
  pending: { bg: "#fefce8", color: "#a16207", label: "Pending" },
  confirmed: { bg: "#eff6ff", color: "#1d4ed8", label: "Confirmed" },
  packed: { bg: "#fdf4ff", color: "#86198f", label: "Packed" },
  dispatched: { bg: "#e0f2fe", color: "#0369a1", label: "Dispatched" },
  delivered: { bg: "#ecfdf5", color: "#047857", label: "Delivered" },
  cancelled: { bg: "#fef2f2", color: "#b91c1c", label: "Cancelled" },
  returned: { bg: "#f3e8ff", color: "#6b21a8", label: "Returned" },
};

const SOURCE_LABELS = {
  pos: "POS Counter",
  whatsapp: "WhatsApp AI",
  web_agent: "Web Voice AI",
  dashboard: "Dashboard",
};

export default function RetailOrdersPOS({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [orders, setOrders] = useState([]);
  const [products, setProducts] = useState([]);
  const [summary, setSummary] = useState({
    total_orders: 0,
    today_orders: 0,
    today_revenue: 0,
    pending_count: 0,
    delivered_count: 0,
    returned_count: 0,
  });
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  // POS Modal
  const [showPosModal, setShowPosModal] = useState(false);
  const [productQuery, setProductQuery] = useState("");
  const [cart, setCart] = useState([]);
  const [posForm, setPosForm] = useState({
    customer_name: "",
    customer_phone: "",
    order_type: "pos_walkin",
    payment_method: "cash",
    delivery_address: "",
    discount_amount: "0",
    notes: "",
  });
  const [posError, setPosError] = useState("");

  // Return Modal
  const [returnTarget, setReturnTarget] = useState(null);
  const [returnForm, setReturnForm] = useState({
    reason: "",
    refund_amount: "",
    restock_items: true,
  });

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(""), 3500);
  };

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = {};
      if (statusFilter !== "all") params.status = statusFilter;
      if (search.trim()) params.search = search.trim();
      const { data } = await retailApi.listOrders(params);
      setOrders(data?.results || []);
      if (data?.summary) setSummary(data.summary);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load retail orders.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search]);

  const loadCatalog = useCallback(async () => {
    try {
      const { data } = await retailApi.listProducts();
      setProducts(data?.results || []);
    } catch {
      // non-blocking
    }
  }, []);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  const openPosModal = async () => {
    setPosError("");
    setCart([]);
    setProductQuery("");
    setPosForm({
      customer_name: "",
      customer_phone: "",
      order_type: "pos_walkin",
      payment_method: "cash",
      delivery_address: "",
      discount_amount: "0",
      notes: "",
    });
    setShowPosModal(true);
    await loadCatalog();
  };

  // Flatten catalog into selectable SKUs (individual variants or simple products)
  const selectableItems = useMemo(() => {
    const q = productQuery.trim().toLowerCase();
    const list = [];
    for (const p of products) {
      if (p.variants && p.variants.length > 0) {
        for (const v of p.variants) {
          const title = `${p.name} (${v.label})`;
          if (!q || title.toLowerCase().includes(q) || v.variant_sku.toLowerCase().includes(q) || p.sku.toLowerCase().includes(q)) {
            list.push({
              key: `v-${v.id}`,
              product_id: p.id,
              variant_id: v.id,
              name: p.name,
              variant_label: v.label,
              sku: v.variant_sku,
              price: Number(v.effective_price || p.selling_price || 0),
              tax_percent: Number(p.tax_percent || 0),
              stock_qty: Number(v.stock_qty || 0),
            });
          }
        }
      } else {
        if (!q || p.name.toLowerCase().includes(q) || p.sku.toLowerCase().includes(q)) {
          list.push({
            key: `p-${p.id}`,
            product_id: p.id,
            variant_id: null,
            name: p.name,
            variant_label: "",
            sku: p.sku,
            price: Number(p.selling_price || 0),
            tax_percent: Number(p.tax_percent || 0),
            stock_qty: Number(p.stock_qty || 0),
          });
        }
      }
    }
    return list;
  }, [products, productQuery]);

  const addToCart = (item) => {
    setPosError("");
    setCart((prev) => {
      const existing = prev.find((c) => c.key === item.key);
      if (existing) {
        return prev.map((c) => (c.key === item.key ? { ...c, quantity: c.quantity + 1 } : c));
      }
      return [...prev, { ...item, quantity: 1 }];
    });
  };

  const updateCartQty = (key, nextQty) => {
    setPosError("");
    if (nextQty <= 0) {
      setCart((prev) => prev.filter((c) => c.key !== key));
      return;
    }
    setCart((prev) => prev.map((c) => (c.key === key ? { ...c, quantity: nextQty } : c)));
  };

  const cartTotals = useMemo(() => {
    let subtotal = 0;
    let tax = 0;
    for (const c of cart) {
      const line = c.price * c.quantity;
      subtotal += line;
      tax += line * (c.tax_percent / 100);
    }
    const disc = Math.min(subtotal, Math.max(0, Number(posForm.discount_amount || 0)));
    const total = Math.max(0, subtotal - disc + tax);
    return { subtotal, tax, discount: disc, total };
  }, [cart, posForm.discount_amount]);

  const handleCheckout = async (e) => {
    e.preventDefault();
    if (cart.length === 0) {
      setPosError("Please add at least one product to the cart.");
      return;
    }
    setSaving(true);
    setPosError("");
    try {
      const payload = {
        customer_name: posForm.customer_name.trim() || "Walk-in Customer",
        customer_phone: posForm.customer_phone.trim(),
        order_type: posForm.order_type,
        source: "pos",
        delivery_address: posForm.delivery_address.trim(),
        discount_amount: Number(posForm.discount_amount || 0),
        payment_method: posForm.payment_method,
        notes: posForm.notes.trim(),
        items: cart.map((c) => ({
          product_id: c.product_id,
          variant_id: c.variant_id,
          quantity: c.quantity,
        })),
      };
      const { data } = await retailApi.createOrder(payload);
      setShowPosModal(false);
      showToast(`Created order ${data.order_number} (${formatMoney(data.total_amount)}).`);
      await Promise.all([loadOrders(), loadCatalog()]);
    } catch (err) {
      const d = err?.response?.data;
      setPosError(d?.error || d?.detail || "Could not complete checkout.");
    } finally {
      setSaving(false);
    }
  };

  const handleStatusUpdate = async (order, nextStatus, extra = {}) => {
    setError("");
    try {
      await retailApi.updateOrder(order.id, { status: nextStatus, ...extra });
      showToast(`Order ${order.order_number} updated to ${nextStatus}.`);
      await loadOrders();
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to update order.");
    }
  };

  const openReturnModal = (order) => {
    setReturnTarget(order);
    setReturnForm({
      reason: "Customer requested return / exchange",
      refund_amount: String(order.total_amount ?? 0),
      restock_items: true,
    });
  };

  const handleProcessReturn = async (e) => {
    e.preventDefault();
    if (!returnTarget) return;
    setSaving(true);
    setError("");
    try {
      const { data } = await retailApi.returnOrder(returnTarget.id, {
        reason: returnForm.reason.trim(),
        refund_amount: Number(returnForm.refund_amount || 0),
        restock_items: Boolean(returnForm.restock_items),
      });
      setReturnTarget(null);
      showToast(data?.detail || `Return processed for ${returnTarget.order_number}.`);
      await loadOrders();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not process return.");
    } finally {
      setSaving(false);
    }
  };

  const handlePrintReceipt = (order) => {
    const win = window.open("", "_blank", "width=420,height=640");
    if (!win) return;
    const itemRows = (order.items || [])
      .map(
        (i) =>
          `<tr>
            <td style="padding:4px 0;">${i.item_title}${i.variant_label ? ` <small>(${i.variant_label})</small>` : ""}</td>
            <td style="text-align:center;">${i.quantity}</td>
            <td style="text-align:right;">${formatMoney(i.line_total)}</td>
          </tr>`
      )
      .join("");
    win.document.write(`
      <html>
        <head><title>Receipt ${order.order_number}</title></head>
        <body style="font-family:system-ui,sans-serif;max-width:340px;margin:18px auto;color:#0f172a;font-size:13px;">
          <h2 style="margin:0;text-align:center;">Store Receipt</h2>
          <p style="margin:4px 0 12px;text-align:center;color:#475569;">${order.order_number} • ${order.order_type_label}</p>
          <div style="border-top:1px dashed #cbd5e1;border-bottom:1px dashed #cbd5e1;padding:8px 0;margin-bottom:10px;">
            <div><strong>Customer:</strong> ${order.customer_name}</div>
            ${order.customer_phone ? `<div><strong>Phone:</strong> ${order.customer_phone}</div>` : ""}
            <div><strong>Payment:</strong> ${order.payment_method_label} (${order.payment_status_label})</div>
          </div>
          <table style="width:100%;border-collapse:collapse;">
            <thead><tr style="border-bottom:1px solid #cbd5e1;text-align:left;font-size:11.5px;"><th>Item</th><th style="text-align:center;">Qty</th><th style="text-align:right;">Total</th></tr></thead>
            <tbody>${itemRows}</tbody>
          </table>
          <div style="border-top:1px dashed #cbd5e1;margin-top:10px;padding-top:8px;display:grid;gap:4px;">
            <div style="display:flex;justify-content:space-between;"><span>Subtotal</span><span>${formatMoney(order.subtotal)}</span></div>
            <div style="display:flex;justify-content:space-between;"><span>Discount</span><span>- ${formatMoney(order.discount_amount)}</span></div>
            <div style="display:flex;justify-content:space-between;"><span>Tax</span><span>${formatMoney(order.tax_amount)}</span></div>
            <div style="display:flex;justify-content:space-between;font-weight:800;font-size:15px;"><span>Total</span><span>${formatMoney(order.total_amount)}</span></div>
          </div>
          <p style="text-align:center;margin-top:18px;font-size:11.5px;color:#64748b;">Thank you for shopping with us!</p>
          <script>window.print();</script>
        </body>
      </html>
    `);
    win.document.close();
  };

  const kpiCards = [
    { label: "Total Orders", value: summary.total_orders || 0, color: "#0f172a" },
    { label: "Today's Orders", value: summary.today_orders || 0, color: "#86198f" },
    { label: "Today's Revenue", value: formatMoney(summary.today_revenue), color: "#047857" },
    { label: "Pending", value: summary.pending_count || 0, color: "#b45309" },
    { label: "Delivered", value: summary.delivered_count || 0, color: "#047857" },
    { label: "Returned", value: summary.returned_count || 0, color: "#6b21a8" },
  ];

  return (
    <Layout
      title="Retail POS & Orders Desk"
      subtitle="Walk-in POS counter checkout, AI/online order dispatch, atomic stock deduction, returns restock, and receipts."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 16 }}>
        {/* KPI Strip */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))", gap: 12 }}>
          {kpiCards.map((k) => (
            <div key={k.label} style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 16px" }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>{k.label}</div>
              <div style={{ fontSize: 21, fontWeight: 800, color: k.color, marginTop: 6 }}>{k.value}</div>
            </div>
          ))}
        </div>

        {/* Status Tabs + CTA */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "12px 16px", display: "grid", gap: 10 }}>
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {STATUS_TABS.map((t) => {
                const active = statusFilter === t.key;
                return (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setStatusFilter(t.key)}
                    style={{
                      border: active ? `1.5px solid ${ACCENT}` : "1px solid #e2e8f0",
                      background: active ? "#fdf4ff" : "#fff",
                      color: active ? "#86198f" : "#475569",
                      borderRadius: 999,
                      padding: "6px 12px",
                      fontSize: 12,
                      fontWeight: 700,
                      cursor: "pointer",
                    }}
                  >
                    {t.label}
                  </button>
                );
              })}
            </div>

            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                type="text"
                placeholder="Search order #, customer, phone..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ padding: "8px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
              <button
                type="button"
                onClick={openPosModal}
                style={{
                  border: "none",
                  background: ACCENT,
                  color: "#240729",
                  borderRadius: 10,
                  padding: "9px 16px",
                  fontSize: 13,
                  fontWeight: 800,
                  cursor: "pointer",
                  whiteSpace: "nowrap",
                  boxShadow: "0 4px 12px rgba(255, 119, 255, 0.28)",
                }}
              >
                + New POS / Store Order
              </button>
            </div>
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

        {/* Orders Table */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
          {loading ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading orders...</div>
          ) : orders.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>No retail orders found.</div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "10px 14px" }}>Order</th>
                    <th style={{ padding: "10px 14px" }}>Customer</th>
                    <th style={{ padding: "10px 14px" }}>Items</th>
                    <th style={{ padding: "10px 14px" }}>Total &amp; Payment</th>
                    <th style={{ padding: "10px 14px" }}>Status</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((o) => {
                    const st = STATUS_BADGES[o.status] || STATUS_BADGES.pending;
                    return (
                      <tr key={o.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 800, color: "#0f172a" }}>{o.order_number}</div>
                          <div style={{ fontSize: 11, color: "#64748b" }}>
                            {o.order_type_label} • {SOURCE_LABELS[o.source] || o.source_label}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 700, color: "#0f172a" }}>{o.customer_name}</div>
                          <div style={{ fontSize: 11.5, color: "#64748b" }}>
                            {[o.customer_code, o.customer_phone].filter(Boolean).join(" • ") || "Walk-in"}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px", maxWidth: 260 }}>
                          {(o.items || []).map((it) => (
                            <div key={it.id} style={{ fontSize: 12, color: "#334155" }}>
                              {it.quantity}× {it.item_title}{it.variant_label ? ` (${it.variant_label})` : ""}
                            </div>
                          ))}
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 800, color: "#0f172a" }}>{formatMoney(o.total_amount)}</div>
                          <div style={{ fontSize: 11, color: o.payment_status === "paid" ? "#047857" : "#b45309", fontWeight: 700 }}>
                            {o.payment_method_label} • {o.payment_status_label}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <span style={{ fontSize: 11, fontWeight: 700, background: st.bg, color: st.color, padding: "3px 9px", borderRadius: 999 }}>
                            {st.label}
                          </span>
                        </td>
                        <td style={{ padding: "12px 14px", textAlign: "right", whiteSpace: "nowrap" }}>
                          <div style={{ display: "inline-flex", gap: 5, flexWrap: "wrap", justifyContent: "flex-end" }}>
                            {o.status === "pending" && (
                              <button
                                type="button"
                                onClick={() => handleStatusUpdate(o, "confirmed")}
                                style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 800, cursor: "pointer" }}
                              >
                                Confirm
                              </button>
                            )}
                            {o.status === "confirmed" && (
                              <button
                                type="button"
                                onClick={() => handleStatusUpdate(o, "packed")}
                                style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#0f172a", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                              >
                                Pack
                              </button>
                            )}
                            {o.status === "packed" && (
                              <button
                                type="button"
                                onClick={() => handleStatusUpdate(o, "dispatched")}
                                style={{ border: "1px solid #bfdbfe", background: "#eff6ff", color: "#1d4ed8", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                              >
                                Dispatch
                              </button>
                            )}
                            {o.status === "dispatched" && (
                              <button
                                type="button"
                                onClick={() => handleStatusUpdate(o, "delivered", { payment_status: "paid" })}
                                style={{ border: "none", background: "#059669", color: "#fff", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                              >
                                Deliver
                              </button>
                            )}
                            {!["cancelled", "returned"].includes(o.status) && (
                              <button
                                type="button"
                                onClick={() => openReturnModal(o)}
                                style={{ border: "1px solid #e9d5ff", background: "#faf5ff", color: "#6b21a8", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                              >
                                Return
                              </button>
                            )}
                            {!["cancelled", "returned", "delivered"].includes(o.status) && (
                              <button
                                type="button"
                                onClick={() => handleStatusUpdate(o, "cancelled")}
                                style={{ border: "1px solid #fecaca", background: "#fff", color: "#b91c1c", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                              >
                                Cancel
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => handlePrintReceipt(o)}
                              style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#334155", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}
                            >
                              🖨️ Receipt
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

      {/* POS / Store Order Modal */}
      {showPosModal && (
        <div
          onClick={() => setShowPosModal(false)}
          style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.5)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleCheckout}
            style={{ width: "100%", maxWidth: 820, maxHeight: "92vh", overflowY: "auto", background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 14 }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>🛍️ New POS / Store Order</h3>
              <button type="button" onClick={() => setShowPosModal(false)} style={{ border: "none", background: "transparent", fontSize: 18, cursor: "pointer" }}>
                ✕
              </button>
            </div>

            {posError && (
              <div style={{ background: "#fef2f2", border: "1px solid #fecaca", color: "#991b1b", borderRadius: 9, padding: "9px 12px", fontSize: 12.5, fontWeight: 700 }}>
                ⚠️ {posError}
              </div>
            )}

            <div style={{ display: "grid", gridTemplateColumns: "1.1fr 1fr", gap: 14 }}>
              {/* Product / Variant Picker */}
              <div style={{ border: "1px solid #e2e8f0", borderRadius: 12, padding: 12, display: "grid", gap: 8, alignContent: "start" }}>
                <input
                  type="text"
                  placeholder="Search product or variant SKU..."
                  value={productQuery}
                  onChange={(e) => setProductQuery(e.target.value)}
                  style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
                />
                <div style={{ maxHeight: 280, overflowY: "auto", display: "grid", gap: 6 }}>
                  {selectableItems.map((it) => (
                    <button
                      key={it.key}
                      type="button"
                      disabled={it.stock_qty <= 0}
                      onClick={() => addToCart(it)}
                      style={{
                        textAlign: "left",
                        border: "1px solid #e2e8f0",
                        background: it.stock_qty > 0 ? "#fff" : "#f8fafc",
                        borderRadius: 9,
                        padding: "8px 10px",
                        cursor: it.stock_qty > 0 ? "pointer" : "not-allowed",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 8,
                        opacity: it.stock_qty > 0 ? 1 : 0.55,
                      }}
                    >
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 12.5, color: "#0f172a" }}>
                          {it.name}{it.variant_label ? ` (${it.variant_label})` : ""}
                        </div>
                        <div style={{ fontSize: 11, color: "#64748b" }}>
                          {it.sku} • {formatMoney(it.price)}
                        </div>
                      </div>
                      <span style={{ fontSize: 11, fontWeight: 800, color: it.stock_qty <= 5 ? "#b45309" : "#047857", background: "#f8fafc", padding: "2px 7px", borderRadius: 999 }}>
                        {it.stock_qty} left
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Cart & Checkout Details */}
              <div style={{ display: "grid", gap: 10, alignContent: "start" }}>
                <div style={{ border: "1px solid #e2e8f0", borderRadius: 12, padding: 12, display: "grid", gap: 8 }}>
                  <div style={{ fontWeight: 800, fontSize: 13 }}>Cart ({cart.length})</div>
                  {cart.length === 0 ? (
                    <div style={{ fontSize: 12, color: "#64748b" }}>Click a product on the left to add it to this order.</div>
                  ) : (
                    cart.map((c) => (
                      <div key={c.key} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6, fontSize: 12.5 }}>
                        <div style={{ flex: 1 }}>
                          <div style={{ fontWeight: 700 }}>{c.name}{c.variant_label ? ` (${c.variant_label})` : ""}</div>
                          <div style={{ fontSize: 11, color: "#64748b" }}>{formatMoney(c.price)} each</div>
                        </div>
                        <div style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                          <button type="button" onClick={() => updateCartQty(c.key, c.quantity - 1)} style={{ width: 22, height: 22, borderRadius: 6, border: "1px solid #cbd5e1", background: "#fff", cursor: "pointer" }}>−</button>
                          <span style={{ fontWeight: 800, minWidth: 18, textAlign: "center" }}>{c.quantity}</span>
                          <button type="button" onClick={() => updateCartQty(c.key, c.quantity + 1)} style={{ width: 22, height: 22, borderRadius: 6, border: "1px solid #cbd5e1", background: "#fff", cursor: "pointer" }}>+</button>
                        </div>
                      </div>
                    ))
                  )}
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                  <input
                    placeholder="Customer Name"
                    value={posForm.customer_name}
                    onChange={(e) => setPosForm({ ...posForm, customer_name: e.target.value })}
                    style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
                  />
                  <input
                    placeholder="Phone (03xx-xxxxxxx)"
                    value={posForm.customer_phone}
                    onChange={(e) => setPosForm({ ...posForm, customer_phone: e.target.value })}
                    style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
                  />
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8 }}>
                  <select
                    value={posForm.order_type}
                    onChange={(e) => setPosForm({ ...posForm, order_type: e.target.value })}
                    style={{ padding: "8px 8px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5, background: "#fff" }}
                  >
                    <option value="pos_walkin">POS Walk-in</option>
                    <option value="delivery">Delivery</option>
                    <option value="pickup">Store Pickup</option>
                  </select>
                  <select
                    value={posForm.payment_method}
                    onChange={(e) => setPosForm({ ...posForm, payment_method: e.target.value })}
                    style={{ padding: "8px 8px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5, background: "#fff" }}
                  >
                    <option value="cash">Cash</option>
                    <option value="card">Card</option>
                    <option value="online">Online</option>
                    <option value="cod">COD</option>
                  </select>
                  <input
                    type="number"
                    min="0"
                    placeholder={`Discount ${currLabel}`}
                    value={posForm.discount_amount}
                    onChange={(e) => setPosForm({ ...posForm, discount_amount: e.target.value })}
                    style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
                  />
                </div>

                {posForm.order_type !== "pos_walkin" && (
                  <input
                    placeholder="Delivery Address"
                    value={posForm.delivery_address}
                    onChange={(e) => setPosForm({ ...posForm, delivery_address: e.target.value })}
                    style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
                  />
                )}

                <div style={{ background: "#fdf4ff", border: "1px solid #f0abfc", borderRadius: 10, padding: "10px 12px", fontSize: 12.5, display: "grid", gap: 4 }}>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Subtotal</span><span>{formatMoney(cartTotals.subtotal)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Tax + Discount</span><span>+{formatMoney(cartTotals.tax)} / -{formatMoney(cartTotals.discount)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 800, fontSize: 14.5, color: "#240729" }}>
                    <span>Grand Total</span><span>{formatMoney(cartTotals.total)}</span>
                  </div>
                </div>

                <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                  <button type="button" onClick={() => setShowPosModal(false)} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 9, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}>
                    Cancel
                  </button>
                  <button type="submit" disabled={saving} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 9, padding: "8px 18px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}>
                    {saving ? "Processing..." : "Complete Checkout"}
                  </button>
                </div>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* Return & Restock Modal */}
      {returnTarget && (
        <div
          onClick={() => setReturnTarget(null)}
          style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.5)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleProcessReturn}
            style={{ width: "100%", maxWidth: 440, background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 12 }}
          >
            <h3 style={{ margin: 0, fontSize: 16.5, fontWeight: 800 }}>↩️ Process Return ({returnTarget.order_number})</h3>
            <input
              type="number"
              min="0"
              max={returnTarget.total_amount}
              required
              placeholder={`Refund Amount (${currLabel})`}
              value={returnForm.refund_amount}
              onChange={(e) => setReturnForm({ ...returnForm, refund_amount: e.target.value })}
              style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
            />
            <textarea
              rows={2}
              placeholder="Reason for return"
              value={returnForm.reason}
              onChange={(e) => setReturnForm({ ...returnForm, reason: e.target.value })}
              style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
            />
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, fontWeight: 700, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={returnForm.restock_items}
                onChange={(e) => setReturnForm({ ...returnForm, restock_items: e.target.checked })}
              />
              Automatically restock items back into inventory
            </label>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" onClick={() => setReturnTarget(null)} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 9, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}>
                Cancel
              </button>
              <button type="submit" disabled={saving} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 9, padding: "8px 16px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}>
                {saving ? "Processing..." : "Confirm Return"}
              </button>
            </div>
          </form>
        </div>
      )}
    </Layout>
  );
}
