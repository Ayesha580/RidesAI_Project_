import { useCallback, useEffect, useMemo, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney, getCurrencyLabel } from "../constants/currency";
import { pharmacyApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const FILTER_TABS = [
  { key: "all", label: "All Orders" },
  { key: "awaiting_rx", label: "Awaiting Rx" },
  { key: "active", label: "Pending / Packed" },
  { key: "out_for_delivery", label: "Out for Delivery" },
  { key: "completed", label: "Completed" },
];

const STATUS_BADGE = {
  awaiting_rx: { bg: "#fef3c7", color: "#92400e", label: "Awaiting Rx" },
  rx_approved: { bg: "#dcfce7", color: "#166534", label: "Rx Approved" },
  rx_rejected: { bg: "#fee2e2", color: "#991b1b", label: "Rx Rejected" },
  pending: { bg: "#e0f2fe", color: "#075985", label: "Pending" },
  packed: { bg: "#ede9fe", color: "#5b21b6", label: "Packed" },
  out_for_delivery: { bg: "#ffedd5", color: "#9a3412", label: "Out for Delivery" },
  delivered: { bg: "#dcfce7", color: "#166534", label: "Delivered" },
  completed: { bg: "#dcfce7", color: "#166534", label: "Completed" },
  cancelled: { bg: "#f3f4f6", color: "#4b5563", label: "Cancelled" },
};

function formatDateTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("en-PK", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

export default function PharmacyOrdersPOS({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const currLabel = getCurrencyLabel(user?.country);
  const [orders, setOrders] = useState([]);
  const [summary, setSummary] = useState({
    today_orders: 0,
    awaiting_rx: 0,
    ready_or_delivery: 0,
    today_revenue: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState("all");
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState(null);

  // New POS Modal state
  const [showPosModal, setShowPosModal] = useState(false);
  const [medicines, setMedicines] = useState([]);
  const [medSearch, setMedSearch] = useState("");
  const [cart, setCart] = useState([]);
  const [posForm, setPosForm] = useState({
    customer_name: "",
    customer_phone: "",
    delivery_address: "",
    order_type: "walk_in",
    source: "pos",
    payment_method: "cash",
    payment_status: "paid",
    discount: "0",
    delivery_fee: "0",
    notes: "",
    rx_doctor_name: "",
    rx_image_url: "",
  });
  const [savingOrder, setSavingOrder] = useState(false);
  const [posError, setPosError] = useState("");

  // Printable receipt modal
  const [receiptOrder, setReceiptOrder] = useState(null);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = {};
      if (activeTab !== "all") params.status = activeTab;
      if (search.trim()) params.search = search.trim();
      const res = await pharmacyApi.listOrders(params);
      setOrders(res.data?.results || []);
      if (res.data?.summary) setSummary(res.data.summary);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load pharmacy orders.");
    } finally {
      setLoading(false);
    }
  }, [activeTab, search]);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  const openPosModal = async () => {
    setPosError("");
    setCart([]);
    setMedSearch("");
    setPosForm({
      customer_name: "",
      customer_phone: "",
      delivery_address: "",
      order_type: "walk_in",
      source: "pos",
      payment_method: "cash",
      payment_status: "paid",
      discount: "0",
      delivery_fee: "0",
      notes: "",
      rx_doctor_name: "",
      rx_image_url: "",
    });
    setShowPosModal(true);
    try {
      const res = await pharmacyApi.listMedicines({});
      setMedicines(res.data?.results || []);
    } catch {
      setMedicines([]);
    }
  };

  const filteredMeds = useMemo(() => {
    const q = medSearch.trim().toLowerCase();
    if (!q) return medicines.slice(0, 30);
    return medicines
      .filter(
        (m) =>
          String(m.brand_name || "").toLowerCase().includes(q) ||
          String(m.generic_name || "").toLowerCase().includes(q) ||
          String(m.sku || "").toLowerCase().includes(q)
      )
      .slice(0, 30);
  }, [medicines, medSearch]);

  const addToCart = (med) => {
    setCart((prev) => {
      const existing = prev.find((i) => i.medicine_id === med.id);
      if (existing) {
        return prev.map((i) =>
          i.medicine_id === med.id ? { ...i, quantity: i.quantity + 1 } : i
        );
      }
      return [
        ...prev,
        {
          medicine_id: med.id,
          brand_name: med.brand_name,
          unit_price: Number(med.unit_price || 0),
          requires_prescription: Boolean(med.requires_prescription),
          available_stock: Number(med.total_stock || 0),
          quantity: 1,
        },
      ];
    });
  };

  const updateCartQty = (medicineId, delta) => {
    setCart((prev) =>
      prev
        .map((i) =>
          i.medicine_id === medicineId ? { ...i, quantity: i.quantity + delta } : i
        )
        .filter((i) => i.quantity > 0)
    );
  };

  const cartSubtotal = useMemo(
    () => cart.reduce((acc, i) => acc + i.unit_price * i.quantity, 0),
    [cart]
  );
  const cartHasRx = useMemo(() => cart.some((i) => i.requires_prescription), [cart]);
  const cartTotal = useMemo(() => {
    const disc = Math.max(0, Number(posForm.discount || 0));
    const fee = Math.max(0, Number(posForm.delivery_fee || 0));
    return Math.max(0, cartSubtotal - disc + fee);
  }, [cartSubtotal, posForm.discount, posForm.delivery_fee]);

  const handleCreateOrder = async (e) => {
    e.preventDefault();
    if (cart.length === 0) {
      setPosError("Add at least one medicine to the order.");
      return;
    }
    setSavingOrder(true);
    setPosError("");
    try {
      const payload = {
        ...posForm,
        customer_name: posForm.customer_name.trim() || "Walk-in Customer",
        discount: Number(posForm.discount || 0),
        delivery_fee: Number(posForm.delivery_fee || 0),
        items: cart.map((c) => ({
          medicine_id: c.medicine_id,
          quantity: c.quantity,
          unit_price: c.unit_price,
        })),
      };
      const res = await pharmacyApi.createOrder(payload);
      setShowPosModal(false);
      setReceiptOrder(res.data);
      await loadOrders();
    } catch (err) {
      setPosError(err?.response?.data?.detail || "Could not create order. Check available stock.");
    } finally {
      setSavingOrder(false);
    }
  };

  const handleStatusUpdate = async (orderId, patch) => {
    setBusyId(orderId);
    try {
      await pharmacyApi.updateOrder(orderId, patch);
      await loadOrders();
    } catch (err) {
      setError(err?.response?.data?.detail || "Status update failed.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <Layout title="Pharmacy Orders & POS">
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "8px 4px 32px" }}>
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
              Pharmacy Orders &amp; POS
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Atomic FIFO batch deduction, Rx compliance hold, and 1-click walk-in receipts.
            </p>
          </div>
          <button
            type="button"
            onClick={openPosModal}
            style={{
              background: ACCENT,
              color: "#111827",
              border: "none",
              borderRadius: 10,
              padding: "10px 18px",
              fontWeight: 700,
              fontSize: 14,
              cursor: "pointer",
              boxShadow: "0 2px 10px rgba(255,119,255,0.28)",
            }}
          >
            + New POS / Order
          </button>
        </div>

        {/* KPI Strip */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
            gap: 14,
            marginBottom: 20,
          }}
        >
          {[
            { label: "Today's Orders", value: summary.today_orders, accent: "#111827" },
            { label: "Awaiting Rx Verification", value: summary.awaiting_rx, accent: "#b45309" },
            { label: "Packed / Out for Delivery", value: summary.ready_or_delivery, accent: "#6d28d9" },
            { label: "Today's Paid Revenue", value: formatMoney(summary.today_revenue), accent: "#047857" },
          ].map((kpi) => (
            <div
              key={kpi.label}
              style={{
                background: "#fff",
                border: "1px solid #e5e7eb",
                borderRadius: 14,
                padding: "16px 18px",
                boxShadow: "0 1px 3px rgba(0,0,0,0.03)",
              }}
            >
              <div style={{ fontSize: 12, fontWeight: 600, color: "#6b7280", marginBottom: 6 }}>
                {kpi.label}
              </div>
              <div style={{ fontSize: 24, fontWeight: 800, color: kpi.accent }}>{kpi.value}</div>
            </div>
          ))}
        </div>

        {/* Filters & Search */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
            marginBottom: 16,
          }}
        >
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {FILTER_TABS.map((tab) => {
              const active = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setActiveTab(tab.key)}
                  style={{
                    padding: "7px 14px",
                    borderRadius: 999,
                    border: active ? `1px solid ${ACCENT}` : "1px solid #e5e7eb",
                    background: active ? "rgba(255,119,255,0.16)" : "#fff",
                    color: "#111827",
                    fontWeight: active ? 700 : 500,
                    fontSize: 13,
                    cursor: "pointer",
                  }}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search order #, customer, phone..."
            style={{
              padding: "8px 14px",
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

        {/* Orders Table */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e5e7eb",
            borderRadius: 14,
            overflow: "hidden",
          }}
        >
          {loading ? (
            <div style={{ padding: 40, textAlign: "center", color: "#6b7280", fontSize: 14 }}>
              Loading pharmacy orders...
            </div>
          ) : orders.length === 0 ? (
            <div style={{ padding: 48, textAlign: "center", color: "#6b7280" }}>
              <div style={{ fontSize: 15, fontWeight: 600, color: "#111827", marginBottom: 4 }}>
                No orders found
              </div>
              <div style={{ fontSize: 13 }}>
                Click &ldquo;+ New POS / Order&rdquo; to ring up a walk-in or delivery order.
              </div>
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Order #</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Customer</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Items</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Type / Source</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Total</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563" }}>Status</th>
                    <th style={{ padding: "12px 14px", fontWeight: 600, color: "#4b5563", textAlign: "right" }}>
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((ord) => {
                    const badge = STATUS_BADGE[ord.status] || {
                      bg: "#f3f4f6",
                      color: "#374151",
                      label: ord.status_label || ord.status,
                    };
                    const isBusy = busyId === ord.id;
                    return (
                      <tr key={ord.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                        <td style={{ padding: "12px 14px", fontWeight: 700, color: "#111827" }}>
                          <div>{ord.order_number}</div>
                          <div style={{ fontSize: 11, fontWeight: 400, color: "#6b7280" }}>
                            {formatDateTime(ord.created_at)}
                          </div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 600, color: "#111827" }}>{ord.customer_name}</div>
                          <div style={{ fontSize: 12, color: "#6b7280" }}>{ord.customer_phone || "—"}</div>
                        </td>
                        <td style={{ padding: "12px 14px", maxWidth: 260 }}>
                          {(ord.items || []).map((it) => (
                            <div key={it.id} style={{ fontSize: 12, color: "#374151", marginBottom: 2 }}>
                              {it.quantity}× {it.medicine_name}{" "}
                              {it.requires_prescription && (
                                <span
                                  style={{
                                    background: "#fef3c7",
                                    color: "#92400e",
                                    fontSize: 10,
                                    fontWeight: 700,
                                    padding: "1px 5px",
                                    borderRadius: 4,
                                  }}
                                >
                                  Rx
                                </span>
                              )}
                            </div>
                          ))}
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 500, color: "#111827" }}>{ord.order_type_label}</div>
                          <div style={{ fontSize: 11, color: "#6b7280" }}>{ord.source_label}</div>
                        </td>
                        <td style={{ padding: "12px 14px" }}>
                          <div style={{ fontWeight: 700, color: "#111827" }}>
                            {formatMoney(ord.total_amount)}
                          </div>
                          <span
                            style={{
                              fontSize: 11,
                              fontWeight: 600,
                              color: ord.payment_status === "paid" ? "#047857" : "#b45309",
                            }}
                          >
                            {ord.payment_status === "paid" ? "Paid" : "Unpaid"} · {ord.payment_method_label}
                          </span>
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
                          <div style={{ display: "inline-flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                            {(ord.status === "pending" || ord.status === "rx_approved") && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleStatusUpdate(ord.id, { status: "packed" })}
                                style={actionBtnStyle("#ede9fe", "#5b21b6")}
                              >
                                Pack
                              </button>
                            )}
                            {ord.status === "packed" && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  handleStatusUpdate(ord.id, {
                                    status: ord.order_type === "delivery" ? "out_for_delivery" : "completed",
                                  })
                                }
                                style={actionBtnStyle("#ffedd5", "#9a3412")}
                              >
                                {ord.order_type === "delivery" ? "Dispatch" : "Complete"}
                              </button>
                            )}
                            {ord.status === "out_for_delivery" && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  handleStatusUpdate(ord.id, { status: "delivered", payment_status: "paid" })
                                }
                                style={actionBtnStyle("#dcfce7", "#166534")}
                              >
                                Mark Delivered
                              </button>
                            )}
                            {ord.payment_status !== "paid" &&
                              !["cancelled", "rx_rejected"].includes(ord.status) && (
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => handleStatusUpdate(ord.id, { payment_status: "paid" })}
                                  style={actionBtnStyle("#ecfdf5", "#047857")}
                                >
                                  Mark Paid
                                </button>
                              )}
                            <button
                              type="button"
                              onClick={() => setReceiptOrder(ord)}
                              style={actionBtnStyle("#f3f4f6", "#111827")}
                            >
                              Receipt
                            </button>
                            {!["completed", "delivered", "cancelled", "rx_rejected"].includes(ord.status) && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleStatusUpdate(ord.id, { status: "cancelled" })}
                                style={actionBtnStyle("#fee2e2", "#991b1b")}
                              >
                                Cancel
                              </button>
                            )}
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

      {/* New POS / Order Modal */}
      {showPosModal && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 880 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 18, fontWeight: 700 }}>New POS / Pharmacy Order</h2>
              <button type="button" onClick={() => setShowPosModal(false)} style={closeBtnStyle}>
                ✕
              </button>
            </div>

            {posError && (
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
                {posError}
              </div>
            )}

            <form onSubmit={handleCreateOrder}>
              <div style={{ display: "grid", gridTemplateColumns: "1.1fr 0.9fr", gap: 18 }}>
                {/* Left: Medicine Picker */}
                <div>
                  <label style={labelStyle}>Search &amp; Add Medicines (FIFO Non-Expired Stock)</label>
                  <input
                    type="text"
                    value={medSearch}
                    onChange={(e) => setMedSearch(e.target.value)}
                    placeholder="Type brand, salt/generic, or SKU..."
                    style={{ ...inputStyle, marginBottom: 10 }}
                  />
                  <div
                    style={{
                      maxHeight: 290,
                      overflowY: "auto",
                      border: "1px solid #e5e7eb",
                      borderRadius: 10,
                    }}
                  >
                    {filteredMeds.map((m) => (
                      <div
                        key={m.id}
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          padding: "9px 12px",
                          borderBottom: "1px solid #f3f4f6",
                          gap: 8,
                        }}
                      >
                        <div>
                          <div style={{ fontWeight: 600, fontSize: 13, color: "#111827" }}>
                            {m.brand_name}{" "}
                            {m.requires_prescription && (
                              <span
                                style={{
                                  background: "#fef3c7",
                                  color: "#92400e",
                                  fontSize: 10,
                                  fontWeight: 700,
                                  padding: "1px 5px",
                                  borderRadius: 4,
                                }}
                              >
                                Rx
                              </span>
                            )}
                          </div>
                          <div style={{ fontSize: 11, color: "#6b7280" }}>
                            {m.generic_name} · Stock: <strong>{m.total_stock ?? 0}</strong> ·{" "}
                            {formatMoney(m.unit_price)}
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={(m.total_stock ?? 0) <= 0}
                          onClick={() => addToCart(m)}
                          style={{
                            padding: "5px 11px",
                            borderRadius: 8,
                            border: "none",
                            background: (m.total_stock ?? 0) > 0 ? ACCENT : "#e5e7eb",
                            color: "#111827",
                            fontWeight: 700,
                            fontSize: 12,
                            cursor: (m.total_stock ?? 0) > 0 ? "pointer" : "not-allowed",
                          }}
                        >
                          + Add
                        </button>
                      </div>
                    ))}
                  </div>

                  {/* Cart */}
                  <div style={{ marginTop: 14 }}>
                    <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 6 }}>
                      Cart ({cart.length} items)
                    </div>
                    {cart.length === 0 ? (
                      <div style={{ fontSize: 12, color: "#6b7280", padding: "10px 0" }}>
                        No medicines added yet.
                      </div>
                    ) : (
                      <div style={{ border: "1px solid #e5e7eb", borderRadius: 10, padding: 8 }}>
                        {cart.map((item) => (
                          <div
                            key={item.medicine_id}
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              padding: "6px 4px",
                              borderBottom: "1px solid #f3f4f6",
                              fontSize: 13,
                            }}
                          >
                            <div>
                              <strong>{item.brand_name}</strong>
                              <div style={{ fontSize: 11, color: "#6b7280" }}>
                                {formatMoney(item.unit_price)} each
                              </div>
                            </div>
                            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                              <button
                                type="button"
                                onClick={() => updateCartQty(item.medicine_id, -1)}
                                style={qtyBtnStyle}
                              >
                                −
                              </button>
                              <span style={{ fontWeight: 700, minWidth: 20, textAlign: "center" }}>
                                {item.quantity}
                              </span>
                              <button
                                type="button"
                                onClick={() => updateCartQty(item.medicine_id, 1)}
                                style={qtyBtnStyle}
                              >
                                +
                              </button>
                              <span style={{ fontWeight: 700, minWidth: 72, textAlign: "right" }}>
                                {formatMoney(item.unit_price * item.quantity)}
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                {/* Right: Customer & Billing */}
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                    <div>
                      <label style={labelStyle}>Order Type</label>
                      <select
                        value={posForm.order_type}
                        onChange={(e) => {
                          const nextType = e.target.value;
                          setPosForm((p) => ({
                            ...p,
                            order_type: nextType,
                            source: nextType === "walk_in" ? "pos" : "dashboard",
                            delivery_fee: nextType === "delivery" ? "150" : "0",
                          }));
                        }}
                        style={inputStyle}
                      >
                        <option value="walk_in">Walk-in POS</option>
                        <option value="delivery">Delivery</option>
                        <option value="pickup">Pickup</option>
                      </select>
                    </div>
                    <div>
                      <label style={labelStyle}>Source</label>
                      <select
                        value={posForm.source}
                        onChange={(e) => setPosForm((p) => ({ ...p, source: e.target.value }))}
                        style={inputStyle}
                      >
                        <option value="pos">POS Counter</option>
                        <option value="dashboard">Dashboard</option>
                        <option value="whatsapp">WhatsApp</option>
                        <option value="voice">Voice AI</option>
                      </select>
                    </div>
                  </div>

                  <div>
                    <label style={labelStyle}>Customer Name</label>
                    <input
                      type="text"
                      value={posForm.customer_name}
                      onChange={(e) => setPosForm((p) => ({ ...p, customer_name: e.target.value }))}
                      placeholder="Walk-in Customer"
                      style={inputStyle}
                    />
                  </div>
                  <div>
                    <label style={labelStyle}>Customer Phone (auto-links Customer 360°)</label>
                    <input
                      type="text"
                      value={posForm.customer_phone}
                      onChange={(e) => setPosForm((p) => ({ ...p, customer_phone: e.target.value }))}
                      placeholder="+923001234567"
                      style={inputStyle}
                    />
                  </div>

                  {posForm.order_type === "delivery" && (
                    <div>
                      <label style={labelStyle}>Delivery Address</label>
                      <input
                        type="text"
                        value={posForm.delivery_address}
                        onChange={(e) => setPosForm((p) => ({ ...p, delivery_address: e.target.value }))}
                        placeholder="Street, sector, city..."
                        style={inputStyle}
                      />
                    </div>
                  )}

                  {cartHasRx && posForm.source !== "pos" && (
                    <div
                      style={{
                        background: "#fffbeb",
                        border: "1px solid #fde68a",
                        borderRadius: 10,
                        padding: 10,
                        fontSize: 12,
                        color: "#92400e",
                      }}
                    >
                      <strong>Rx Compliance Hold:</strong> Non-POS orders with Rx items enter{" "}
                      <em>Awaiting Rx</em> until approved in the Rx Verification Queue.
                      <input
                        type="text"
                        value={posForm.rx_doctor_name}
                        onChange={(e) => setPosForm((p) => ({ ...p, rx_doctor_name: e.target.value }))}
                        placeholder="Prescribing doctor name (optional)"
                        style={{ ...inputStyle, marginTop: 8 }}
                      />
                    </div>
                  )}

                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                    <div>
                      <label style={labelStyle}>Payment Method</label>
                      <select
                        value={posForm.payment_method}
                        onChange={(e) => setPosForm((p) => ({ ...p, payment_method: e.target.value }))}
                        style={inputStyle}
                      >
                        <option value="cash">Cash</option>
                        <option value="card">Card</option>
                        <option value="cod">Cash on Delivery</option>
                        <option value="bank_transfer">Bank Transfer</option>
                      </select>
                    </div>
                    <div>
                      <label style={labelStyle}>Payment Status</label>
                      <select
                        value={posForm.payment_status}
                        onChange={(e) => setPosForm((p) => ({ ...p, payment_status: e.target.value }))}
                        style={inputStyle}
                      >
                        <option value="paid">Paid</option>
                        <option value="unpaid">Unpaid</option>
                      </select>
                    </div>
                  </div>

                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                    <div>
                      <label style={labelStyle}>Discount ({currLabel})</label>
                      <input
                        type="number"
                        min="0"
                        value={posForm.discount}
                        onChange={(e) => setPosForm((p) => ({ ...p, discount: e.target.value }))}
                        style={inputStyle}
                      />
                    </div>
                    <div>
                      <label style={labelStyle}>Delivery Fee ({currLabel})</label>
                      <input
                        type="number"
                        min="0"
                        value={posForm.delivery_fee}
                        onChange={(e) => setPosForm((p) => ({ ...p, delivery_fee: e.target.value }))}
                        style={inputStyle}
                      />
                    </div>
                  </div>

                  <div
                    style={{
                      background: "#f9fafb",
                      border: "1px solid #e5e7eb",
                      borderRadius: 10,
                      padding: 12,
                      marginTop: 4,
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                      <span>Subtotal</span>
                      <span>{formatMoney(cartSubtotal)}</span>
                    </div>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: 16,
                        fontWeight: 800,
                        marginTop: 6,
                        paddingTop: 6,
                        borderTop: "1px solid #e5e7eb",
                      }}
                    >
                      <span>Net Total</span>
                      <span>{formatMoney(cartTotal)}</span>
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={savingOrder || cart.length === 0}
                    style={{
                      marginTop: 6,
                      background: ACCENT,
                      color: "#111827",
                      border: "none",
                      borderRadius: 10,
                      padding: "11px 16px",
                      fontWeight: 700,
                      fontSize: 14,
                      cursor: savingOrder || cart.length === 0 ? "not-allowed" : "pointer",
                      opacity: savingOrder || cart.length === 0 ? 0.6 : 1,
                    }}
                  >
                    {savingOrder ? "Creating Order..." : "Confirm Order & Deduct FIFO Stock"}
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Printable Receipt Modal */}
      {receiptOrder && (
        <div style={modalOverlayStyle}>
          <div style={{ ...modalBoxStyle, maxWidth: 440 }}>
            <div className="no-print" style={{ display: "flex", justifyContent: "space-between", marginBottom: 12 }}>
              <span style={{ fontWeight: 700, fontSize: 15 }}>Pharmacy Receipt</span>
              <button type="button" onClick={() => setReceiptOrder(null)} style={closeBtnStyle}>
                ✕
              </button>
            </div>
            <div style={{ border: "1px dashed #d1d5db", borderRadius: 10, padding: 16 }}>
              <div style={{ textAlign: "center", marginBottom: 12 }}>
                <div style={{ fontSize: 18, fontWeight: 800 }}>
                  {receiptOrder.pharmacy?.name || "CarePlus Pharmacy"}
                </div>
                {receiptOrder.pharmacy?.address && (
                  <div style={{ fontSize: 12, color: "#6b7280" }}>{receiptOrder.pharmacy.address}</div>
                )}
                {receiptOrder.pharmacy?.phone && (
                  <div style={{ fontSize: 12, color: "#6b7280" }}>{receiptOrder.pharmacy.phone}</div>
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
                  <div><strong>Order:</strong> {receiptOrder.order_number}</div>
                  <div><strong>Customer:</strong> {receiptOrder.customer_name}</div>
                </div>
                <div style={{ textAlign: "right" }}>
                  <div>{formatDateTime(receiptOrder.created_at)}</div>
                  <div>{receiptOrder.payment_method_label} ({receiptOrder.payment_status})</div>
                </div>
              </div>
              <table style={{ width: "100%", fontSize: 12, borderCollapse: "collapse", marginBottom: 10 }}>
                <thead>
                  <tr style={{ borderBottom: "1px solid #e5e7eb", textAlign: "left" }}>
                    <th style={{ padding: "4px 0" }}>Item</th>
                    <th style={{ padding: "4px 0", textAlign: "center" }}>Qty</th>
                    <th style={{ padding: "4px 0", textAlign: "right" }}>Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {(receiptOrder.items || []).map((it) => (
                    <tr key={it.id} style={{ borderBottom: "1px solid #f3f4f6" }}>
                      <td style={{ padding: "5px 0" }}>{it.medicine_name}</td>
                      <td style={{ padding: "5px 0", textAlign: "center" }}>{it.quantity}</td>
                      <td style={{ padding: "5px 0", textAlign: "right" }}>{formatMoney(it.line_total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div style={{ fontSize: 13, borderTop: "1px solid #e5e7eb", paddingTop: 8 }}>
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span>Subtotal</span>
                  <span>{formatMoney(receiptOrder.subtotal)}</span>
                </div>
                {Number(receiptOrder.discount || 0) > 0 && (
                  <div style={{ display: "flex", justifyContent: "space-between", color: "#047857" }}>
                    <span>Discount</span>
                    <span>− {formatMoney(receiptOrder.discount)}</span>
                  </div>
                )}
                {Number(receiptOrder.delivery_fee || 0) > 0 && (
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <span>Delivery Fee</span>
                    <span>{formatMoney(receiptOrder.delivery_fee)}</span>
                  </div>
                )}
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    fontWeight: 800,
                    fontSize: 15,
                    marginTop: 6,
                  }}
                >
                  <span>Total</span>
                  <span>{formatMoney(receiptOrder.total_amount)}</span>
                </div>
              </div>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 14 }}>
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
                onClick={() => setReceiptOrder(null)}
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

const actionBtnStyle = (bg, color) => ({
  background: bg,
  color,
  border: "none",
  borderRadius: 7,
  padding: "5px 9px",
  fontSize: 11,
  fontWeight: 700,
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
  width: 30,
  height: 30,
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

const qtyBtnStyle = {
  width: 24,
  height: 24,
  borderRadius: 6,
  border: "1px solid #d1d5db",
  background: "#fff",
  cursor: "pointer",
  fontWeight: 700,
};
