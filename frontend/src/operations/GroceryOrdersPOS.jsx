import { useCallback, useEffect, useMemo, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { groceryApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const STATUS_TABS = [
  { key: "all", label: "All Orders" },
  { key: "pending", label: "Pending" },
  { key: "confirmed", label: "Confirmed" },
  { key: "packing", label: "Packing" },
  { key: "out_for_delivery", label: "Out for Delivery" },
  { key: "delivered", label: "Delivered" },
  { key: "cancelled", label: "Cancelled" },
];

const SLOT_OPTIONS = [
  { key: "all", label: "All Slots" },
  { key: "express", label: "Express (45m)" },
  { key: "morning", label: "Morning (9-12)" },
  { key: "afternoon", label: "Afternoon (12-5)" },
  { key: "evening", label: "Evening (5-10)" },
  { key: "walkin", label: "Walk-in / Counter" },
];

const STATUS_BADGES = {
  pending: { bg: "#fefce8", color: "#a16207", label: "Pending" },
  confirmed: { bg: "#eff6ff", color: "#1d4ed8", label: "Confirmed" },
  packing: { bg: "#fdf4ff", color: "#86198f", label: "Packing" },
  out_for_delivery: { bg: "#e0f2fe", color: "#0369a1", label: "Out for Delivery" },
  delivered: { bg: "#ecfdf5", color: "#047857", label: "Delivered" },
  cancelled: { bg: "#fef2f2", color: "#b91c1c", label: "Cancelled" },
};

export default function GroceryOrdersPOS({ staff = false }) {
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
    packing_count: 0,
    out_for_delivery_count: 0,
    delivered_count: 0,
  });
  const [statusFilter, setStatusFilter] = useState("all");
  const [slotFilter, setSlotFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  // POS Modal
  const [showModal, setShowModal] = useState(false);
  const [itemQuery, setItemQuery] = useState("");
  const [cart, setCart] = useState([]);
  const [posForm, setPosForm] = useState({
    customer_name: "",
    customer_phone: "",
    order_type: "pos_walkin",
    delivery_slot: "walkin",
    payment_method: "cash",
    delivery_address: "",
    delivery_fee: "0",
    discount_amount: "0",
    notes: "",
  });
  const [posError, setPosError] = useState("");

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
      if (slotFilter !== "all") params.delivery_slot = slotFilter;
      if (search.trim()) params.search = search.trim();
      const { data } = await groceryApi.listOrders(params);
      setOrders(data?.results || []);
      if (data?.summary) setSummary(data.summary);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load grocery orders.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, slotFilter, search]);

  const loadCatalog = useCallback(async () => {
    try {
      const { data } = await groceryApi.listProducts();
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
    setItemQuery("");
    setPosForm({
      customer_name: "",
      customer_phone: "",
      order_type: "pos_walkin",
      delivery_slot: "walkin",
      payment_method: "cash",
      delivery_address: "",
      delivery_fee: "0",
      discount_amount: "0",
      notes: "",
    });
    setShowModal(true);
    await loadCatalog();
  };

  const filteredProducts = useMemo(() => {
    const q = itemQuery.trim().toLowerCase();
    return products.filter(
      (p) => !q || p.name.toLowerCase().includes(q) || p.sku.toLowerCase().includes(q) || p.brand.toLowerCase().includes(q)
    );
  }, [products, itemQuery]);

  const addToCart = (p) => {
    setPosError("");
    const step = p.unit === "kg" || p.unit === "liter" ? 0.5 : 1;
    setCart((prev) => {
      const existing = prev.find((c) => c.product_id === p.id);
      if (existing) {
        return prev.map((c) => (c.product_id === p.id ? { ...c, quantity: Number((c.quantity + step).toFixed(3)) } : c));
      }
      return [
        ...prev,
        {
          product_id: p.id,
          name: p.name,
          unit: p.unit,
          price: Number(p.selling_price || 0),
          stock_qty: Number(p.stock_qty || 0),
          quantity: 1,
        },
      ];
    });
  };

  const updateCartQty = (pid, rawVal) => {
    setPosError("");
    const qty = Number(rawVal);
    if (Number.isNaN(qty) || qty <= 0) {
      setCart((prev) => prev.filter((c) => c.product_id !== pid));
      return;
    }
    setCart((prev) => prev.map((c) => (c.product_id === pid ? { ...c, quantity: qty } : c)));
  };

  const totals = useMemo(() => {
    const subtotal = cart.reduce((sum, c) => sum + c.price * Number(c.quantity || 0), 0);
    const disc = Math.min(subtotal, Math.max(0, Number(posForm.discount_amount || 0)));
    const fee = Math.max(0, Number(posForm.delivery_fee || 0));
    const total = Math.max(0, subtotal - disc + fee);
    return { subtotal, disc, fee, total };
  }, [cart, posForm.discount_amount, posForm.delivery_fee]);

  const handleCheckout = async (e) => {
    e.preventDefault();
    if (cart.length === 0) {
      setPosError("Please add at least one grocery item to the basket.");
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
        delivery_slot: posForm.delivery_slot,
        delivery_address: posForm.delivery_address.trim(),
        discount_amount: Number(posForm.discount_amount || 0),
        delivery_fee: Number(posForm.delivery_fee || 0),
        payment_method: posForm.payment_method,
        notes: posForm.notes.trim(),
        items: cart.map((c) => ({ product_id: c.product_id, quantity: c.quantity })),
      };
      const { data } = await groceryApi.createOrder(payload);
      setShowModal(false);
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
      await groceryApi.updateOrder(order.id, { status: nextStatus, ...extra });
      showToast(`Order ${order.order_number} updated to ${nextStatus.replace(/_/g, " ")}.`);
      await loadOrders();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not update order.");
    }
  };

  const handleMarkPaid = async (order) => {
    setError("");
    try {
      await groceryApi.updateOrder(order.id, { payment_status: "paid" });
      showToast(`Marked ${order.order_number} as Paid.`);
      await loadOrders();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not update payment status.");
    }
  };

  const handlePrintReceipt = (order) => {
    const win = window.open("", "_blank", "width=420,height=640");
    if (!win) return;
    const rows = (order.items || [])
      .map(
        (i) =>
          `<tr>
            <td style="padding:4px 0;">${i.item_name}</td>
            <td style="text-align:center;">${i.quantity} ${i.unit}</td>
            <td style="text-align:right;">${formatMoney(i.line_total)}</td>
          </tr>`
      )
      .join("");
    win.document.write(`
      <html>
        <head><title>Mart Receipt ${order.order_number}</title></head>
        <body style="font-family:system-ui,sans-serif;max-width:340px;margin:18px auto;color:#0f172a;font-size:13px;">
          <h2 style="margin:0;text-align:center;">Grocery Mart Receipt</h2>
          <p style="margin:4px 0 12px;text-align:center;color:#475569;">${order.order_number} • ${order.delivery_slot_label}</p>
          <div style="border-top:1px dashed #cbd5e1;border-bottom:1px dashed #cbd5e1;padding:8px 0;margin-bottom:10px;">
            <div><strong>Customer:</strong> ${order.customer_name}</div>
            ${order.customer_phone ? `<div><strong>Phone:</strong> ${order.customer_phone}</div>` : ""}
            ${order.delivery_address ? `<div><strong>Address:</strong> ${order.delivery_address}</div>` : ""}
            <div><strong>Payment:</strong> ${order.payment_method_label} (${order.payment_status_label})</div>
          </div>
          <table style="width:100%;border-collapse:collapse;">
            <thead><tr style="border-bottom:1px solid #cbd5e1;text-align:left;font-size:11.5px;"><th>Item</th><th style="text-align:center;">Qty</th><th style="text-align:right;">Total</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
          <div style="border-top:1px dashed #cbd5e1;margin-top:10px;padding-top:8px;display:grid;gap:4px;">
            <div style="display:flex;justify-content:space-between;"><span>Subtotal</span><span>${formatMoney(order.subtotal)}</span></div>
            <div style="display:flex;justify-content:space-between;"><span>Delivery Fee</span><span>${formatMoney(order.delivery_fee)}</span></div>
            <div style="display:flex;justify-content:space-between;"><span>Discount</span><span>- ${formatMoney(order.discount_amount)}</span></div>
            <div style="display:flex;justify-content:space-between;font-weight:800;font-size:15px;"><span>Total</span><span>${formatMoney(order.total_amount)}</span></div>
          </div>
          <p style="text-align:center;margin-top:18px;font-size:11.5px;color:#64748b;">Thank you for shopping fresh with us!</p>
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
    { label: "Packing Queue", value: (summary.pending_count || 0) + (summary.packing_count || 0), color: "#b45309" },
    { label: "Out for Delivery", value: summary.out_for_delivery_count || 0, color: "#0369a1" },
    { label: "Delivered", value: summary.delivered_count || 0, color: "#047857" },
  ];

  return (
    <Layout
      title="Grocery Mart POS & Delivery Orders"
      subtitle="Fractional weight/unit checkout, express/slotted delivery dispatch, khata tracking, and receipts."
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

        {/* Status Tabs + Slot Filter + Search + CTA */}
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
              + New Mart POS / Delivery Order
            </button>
          </div>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              type="text"
              placeholder="Search order #, household name, phone..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ flex: "1 1 240px", padding: "8px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
            />
            <select
              value={slotFilter}
              onChange={(e) => setSlotFilter(e.target.value)}
              style={{ padding: "8px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13, background: "#fff" }}
            >
              {SLOT_OPTIONS.map((s) => (
                <option key={s.key} value={s.key}>{s.label}</option>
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

        {/* Orders Table */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
          {loading ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading grocery orders...</div>
          ) : orders.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>No grocery orders found.</div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "10px 14px" }}>Order / Slot</th>
                    <th style={{ padding: "10px 14px" }}>Customer</th>
                    <th style={{ padding: "10px 14px" }}>Basket Items</th>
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
                          <div style={{ fontSize: 11, color: "#86198f", fontWeight: 700 }}>{o.delivery_slot_label}</div>
                          <div style={{ fontSize: 11, color: "#64748b" }}>{o.source_label}</div>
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
                              {it.quantity} {it.unit} × {it.item_name}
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
                              <button type="button" onClick={() => handleStatusUpdate(o, "confirmed")} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 800, cursor: "pointer" }}>
                                Confirm
                              </button>
                            )}
                            {o.status === "confirmed" && (
                              <button type="button" onClick={() => handleStatusUpdate(o, "packing")} style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#0f172a", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}>
                                Pack
                              </button>
                            )}
                            {o.status === "packing" && (
                              <button type="button" onClick={() => handleStatusUpdate(o, "out_for_delivery")} style={{ border: "1px solid #bfdbfe", background: "#eff6ff", color: "#1d4ed8", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}>
                                Out for Delivery
                              </button>
                            )}
                            {o.status === "out_for_delivery" && (
                              <button type="button" onClick={() => handleStatusUpdate(o, "delivered", { payment_status: "paid" })} style={{ border: "none", background: "#059669", color: "#fff", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}>
                                Deliver
                              </button>
                            )}
                            {o.payment_status !== "paid" && o.status !== "cancelled" && (
                              <button type="button" onClick={() => handleMarkPaid(o)} style={{ border: "1px solid #a7f3d0", background: "#ecfdf5", color: "#047857", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}>
                                Mark Paid
                              </button>
                            )}
                            {!["cancelled", "delivered"].includes(o.status) && (
                              <button type="button" onClick={() => handleStatusUpdate(o, "cancelled")} style={{ border: "1px solid #fecaca", background: "#fff", color: "#b91c1c", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}>
                                Cancel
                              </button>
                            )}
                            <button type="button" onClick={() => handlePrintReceipt(o)} style={{ border: "1px solid #cbd5e1", background: "#fff", color: "#334155", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 700, cursor: "pointer" }}>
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

      {/* POS / Delivery Order Modal */}
      {showModal && (
        <div onClick={() => setShowModal(false)} style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.5)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}>
          <form onClick={(e) => e.stopPropagation()} onSubmit={handleCheckout} style={{ width: "100%", maxWidth: 840, maxHeight: "92vh", overflowY: "auto", background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>🛒 New Mart POS / Delivery Order</h3>
              <button type="button" onClick={() => setShowModal(false)} style={{ border: "none", background: "transparent", fontSize: 18, cursor: "pointer" }}>✕</button>
            </div>

            {posError && (
              <div style={{ background: "#fef2f2", border: "1px solid #fecaca", color: "#991b1b", borderRadius: 9, padding: "9px 12px", fontSize: 12.5, fontWeight: 700 }}>
                ⚠️ {posError}
              </div>
            )}

            <div style={{ display: "grid", gridTemplateColumns: "1.1fr 1fr", gap: 14 }}>
              {/* Grocery Picker */}
              <div style={{ border: "1px solid #e2e8f0", borderRadius: 12, padding: 12, display: "grid", gap: 8, alignContent: "start" }}>
                <input
                  type="text"
                  placeholder="Search grocery items or SKU..."
                  value={itemQuery}
                  onChange={(e) => setItemQuery(e.target.value)}
                  style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
                />
                <div style={{ maxHeight: 300, overflowY: "auto", display: "grid", gap: 6 }}>
                  {filteredProducts.map((p) => {
                    const blocked = p.is_expired || p.stock_qty <= 0;
                    return (
                      <button
                        key={p.id}
                        type="button"
                        disabled={blocked}
                        onClick={() => addToCart(p)}
                        style={{
                          textAlign: "left",
                          border: "1px solid #e2e8f0",
                          background: blocked ? "#f8fafc" : "#fff",
                          borderRadius: 9,
                          padding: "8px 10px",
                          cursor: blocked ? "not-allowed" : "pointer",
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: 8,
                          opacity: blocked ? 0.55 : 1,
                        }}
                      >
                        <div>
                          <div style={{ fontWeight: 700, fontSize: 12.5, color: "#0f172a" }}>{p.name}</div>
                          <div style={{ fontSize: 11, color: "#64748b" }}>
                            {p.sku} • {formatMoney(p.selling_price)} / {p.unit}
                            {p.is_expired ? " • EXPIRED" : ""}
                          </div>
                        </div>
                        <span style={{ fontSize: 11, fontWeight: 800, color: p.is_low_stock ? "#b45309" : "#047857", background: "#f8fafc", padding: "2px 7px", borderRadius: 999 }}>
                          {p.stock_qty} {p.unit}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Cart & Checkout */}
              <div style={{ display: "grid", gap: 10, alignContent: "start" }}>
                <div style={{ border: "1px solid #e2e8f0", borderRadius: 12, padding: 12, display: "grid", gap: 8 }}>
                  <div style={{ fontWeight: 800, fontSize: 13 }}>Basket ({cart.length})</div>
                  {cart.length === 0 ? (
                    <div style={{ fontSize: 12, color: "#64748b" }}>Select items on the left; supports fractional weights (e.g. 0.5, 1.5 kg).</div>
                  ) : (
                    cart.map((c) => (
                      <div key={c.product_id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, fontSize: 12.5 }}>
                        <div style={{ flex: 1 }}>
                          <div style={{ fontWeight: 700 }}>{c.name}</div>
                          <div style={{ fontSize: 11, color: "#64748b" }}>{formatMoney(c.price)} / {c.unit}</div>
                        </div>
                        <div style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                          <input
                            type="number"
                            min="0"
                            step={c.unit === "kg" || c.unit === "liter" ? "0.25" : "1"}
                            value={c.quantity}
                            onChange={(e) => updateCartQty(c.product_id, e.target.value)}
                            style={{ width: 68, padding: "4px 6px", borderRadius: 6, border: "1px solid #cbd5e1", fontSize: 12.5, textAlign: "right", fontWeight: 700 }}
                          />
                          <span style={{ fontSize: 11.5, color: "#64748b", minWidth: 34 }}>{c.unit}</span>
                        </div>
                      </div>
                    ))
                  )}
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                  <input placeholder="Customer Name" value={posForm.customer_name} onChange={(e) => setPosForm({ ...posForm, customer_name: e.target.value })} style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }} />
                  <input placeholder="Phone (03xx-xxxxxxx)" value={posForm.customer_phone} onChange={(e) => setPosForm({ ...posForm, customer_phone: e.target.value })} style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }} />
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8 }}>
                  <select
                    value={posForm.order_type}
                    onChange={(e) => {
                      const ot = e.target.value;
                      setPosForm((prev) => ({
                        ...prev,
                        order_type: ot,
                        delivery_slot: ot === "pos_walkin" ? "walkin" : "express",
                      }));
                    }}
                    style={{ padding: "8px 8px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5, background: "#fff" }}
                  >
                    <option value="pos_walkin">POS Walk-in</option>
                    <option value="delivery">Home Delivery</option>
                    <option value="pickup">Mart Pickup</option>
                  </select>
                  <select
                    value={posForm.delivery_slot}
                    onChange={(e) => setPosForm({ ...posForm, delivery_slot: e.target.value })}
                    style={{ padding: "8px 8px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5, background: "#fff" }}
                  >
                    {SLOT_OPTIONS.filter((s) => s.key !== "all").map((s) => (
                      <option key={s.key} value={s.key}>{s.label}</option>
                    ))}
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
                    <option value="credit">Credit / Khata</option>
                  </select>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                  <input type="number" min="0" placeholder={`Delivery Fee ${currLabel}`} value={posForm.delivery_fee} onChange={(e) => setPosForm({ ...posForm, delivery_fee: e.target.value })} style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }} />
                  <input type="number" min="0" placeholder={`Discount ${currLabel}`} value={posForm.discount_amount} onChange={(e) => setPosForm({ ...posForm, discount_amount: e.target.value })} style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }} />
                </div>

                {posForm.order_type !== "pos_walkin" && (
                  <input placeholder="Delivery Address" value={posForm.delivery_address} onChange={(e) => setPosForm({ ...posForm, delivery_address: e.target.value })} style={{ padding: "8px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }} />
                )}

                <div style={{ background: "#fdf4ff", border: "1px solid #f0abfc", borderRadius: 10, padding: "10px 12px", fontSize: 12.5, display: "grid", gap: 4 }}>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Subtotal</span><span>{formatMoney(totals.subtotal)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Delivery / Discount</span><span>+{formatMoney(totals.fee)} / -{formatMoney(totals.disc)}</span>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 800, fontSize: 14.5, color: "#240729" }}>
                    <span>Grand Total</span><span>{formatMoney(totals.total)}</span>
                  </div>
                </div>

                <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                  <button type="button" onClick={() => setShowModal(false)} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 9, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}>Cancel</button>
                  <button type="submit" disabled={saving} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 9, padding: "8px 18px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}>
                    {saving ? "Processing..." : "Complete Checkout"}
                  </button>
                </div>
              </div>
            </div>
          </form>
        </div>
      )}
    </Layout>
  );
}
