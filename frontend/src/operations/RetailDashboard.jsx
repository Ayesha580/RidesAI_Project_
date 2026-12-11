import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { retailApi } from "../api/operationsApi";
import { formatGreetingName } from "./ClinicDashboard";

const ACCENT = "#ff77ff";

const LEDGER_FILTERS = [
  { key: "all", label: "All" },
  { key: "unpaid", label: "Unpaid / COD" },
  { key: "to_dispatch", label: "To Pack / Dispatch" },
  { key: "completed", label: "Completed" },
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

const NEXT_STATUS_ACTION = {
  pending: { status: "confirmed", label: "Confirm" },
  confirmed: { status: "packed", label: "Pack" },
  packed: { status: "dispatched", label: "Dispatch" },
  dispatched: { status: "delivered", label: "Deliver" },
};

function todayISO() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function shiftISO(isoDate, deltaDays) {
  const d = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(d.getTime())) return todayISO();
  d.setDate(d.getDate() + deltaDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export default function RetailDashboard({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const basePrefix = staff ? "/staff/m" : "/owner/m";

  const [selectedDate, setSelectedDate] = useState(todayISO());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [filter, setFilter] = useState("all");
  const [busyId, setBusyId] = useState(null);

  const loadLedger = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError("");
    try {
      const res = await retailApi.getDashboardLedger(selectedDate);
      setData(res.data || null);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load today's retail store ledger.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    loadLedger();
    const timer = setInterval(() => loadLedger(true), 30000);
    return () => clearInterval(timer);
  }, [loadLedger]);

  const handleMarkPaid = async (row) => {
    setBusyId(row.order_id);
    setError("");
    try {
      await retailApi.updateOrder(row.order_id, { payment_status: "paid" });
      setToast(`Marked ${row.order_number} as Paid.`);
      setTimeout(() => setToast(""), 3000);
      await loadLedger(true);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not update payment status.");
    } finally {
      setBusyId(null);
    }
  };

  const handleAdvanceStatus = async (row, nextStatus) => {
    setBusyId(row.order_id);
    setError("");
    try {
      await retailApi.updateOrder(row.order_id, { status: nextStatus });
      setToast(`Updated ${row.order_number} to ${nextStatus}.`);
      setTimeout(() => setToast(""), 3000);
      await loadLedger(true);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not advance order status.");
    } finally {
      setBusyId(null);
    }
  };

  const summary = data?.today_summary || {
    orders_today: 0,
    pending_dispatch_count: 0,
    delivered_today_count: 0,
    returns_today_count: 0,
    gross_sales_today: 0,
    collected_today: 0,
    pending_cod_or_unpaid: 0,
    refunds_today: 0,
    collection_by_method: { cash: 0, card: 0, online: 0, cod: 0 },
    low_stock_skus_count: 0,
    new_customers_today: 0,
  };
  const lowStockAlerts = data?.low_stock_alerts || [];
  const dailyLedger = useMemo(() => data?.daily_ledger || [], [data]);
  const ledgerTotals = data?.ledger_totals || { total_billed: 0, total_collected: 0, total_balance_due: 0 };

  const filteredLedger = useMemo(() => {
    return dailyLedger.filter((row) => {
      if (filter === "all") return true;
      if (filter === "unpaid") return Number(row.balance_due || 0) > 0 && !["cancelled", "returned"].includes(row.status);
      if (filter === "to_dispatch") return ["pending", "confirmed", "packed"].includes(row.status);
      if (filter === "completed") return row.status === "delivered";
      return true;
    });
  }, [dailyLedger, filter]);

  const filteredTotals = useMemo(() => {
    return filteredLedger.reduce(
      (acc, r) => ({
        billed: acc.billed + Number(r.billed_amount || 0),
        collected: acc.collected + Number(r.amount_paid || 0),
        due: acc.due + Number(r.balance_due || 0),
      }),
      { billed: 0, collected: 0, due: 0 }
    );
  }, [filteredLedger]);

  const methods = summary.collection_by_method || {};
  const pulseCards = [
    {
      label: "Today's Orders",
      value: summary.orders_today ?? 0,
      sub: `${summary.pending_dispatch_count || 0} to pack/dispatch • ${summary.delivered_today_count || 0} delivered`,
      color: "#86198f",
      to: `${basePrefix}/orders`,
    },
    {
      label: "Cash Collected Today",
      value: formatMoney(summary.collected_today),
      sub: `Cash ${formatMoney(methods.cash)} • Card ${formatMoney(methods.card)} • Online ${formatMoney(methods.online)}`,
      color: "#047857",
      to: `${basePrefix}/reports`,
    },
    {
      label: "Pending COD / Dues",
      value: formatMoney(summary.pending_cod_or_unpaid),
      sub: `Gross sales billed: ${formatMoney(summary.gross_sales_today)}`,
      color: summary.pending_cod_or_unpaid > 0 ? "#b45309" : "#64748b",
      to: "#store-register",
    },
    {
      label: "Low-Stock Alerts",
      value: summary.low_stock_skus_count ?? 0,
      sub: `${summary.new_customers_today || 0} new shoppers registered today`,
      color: summary.low_stock_skus_count > 0 ? "#b45309" : "#047857",
      to: `${basePrefix}/products`,
    },
    {
      label: "Returns Today",
      value: summary.returns_today_count ?? 0,
      sub: `Refunded: ${formatMoney(summary.refunds_today)}`,
      color: "#6b21a8",
      to: `${basePrefix}/orders`,
    },
  ];

  const todayStr = todayISO();

  return (
    <Layout
      title={`Welcome back, ${formatGreetingName(user)}`}
      subtitle="Live retail store pulse, low-stock restock alerts, and today's unified cash & order register."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 18 }}>
        {/* Quick Actions + Date Switcher */}
        <div
          style={{
            background: "#fff",
            border: "1px solid #e2e8f0",
            borderRadius: 16,
            padding: "12px 16px",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <Link
              to={`${basePrefix}/orders`}
              style={{
                textDecoration: "none",
                background: ACCENT,
                color: "#240729",
                borderRadius: 10,
                padding: "8px 15px",
                fontSize: 13,
                fontWeight: 800,
                boxShadow: "0 4px 12px rgba(255, 119, 255, 0.28)",
              }}
            >
              + New POS Sale
            </Link>
            <Link
              to={`${basePrefix}/products`}
              style={{
                textDecoration: "none",
                background: "#fff",
                color: "#0f172a",
                border: "1px solid #cbd5e1",
                borderRadius: 10,
                padding: "8px 14px",
                fontSize: 13,
                fontWeight: 700,
              }}
            >
              + Add Product
            </Link>
            <Link
              to={`${basePrefix}/customers`}
              style={{
                textDecoration: "none",
                background: "#fff",
                color: "#0f172a",
                border: "1px solid #cbd5e1",
                borderRadius: 10,
                padding: "8px 14px",
                fontSize: 13,
                fontWeight: 700,
              }}
            >
              Customers 360°
            </Link>
            <Link
              to={`${basePrefix}/reports`}
              style={{
                textDecoration: "none",
                background: "#fdf4ff",
                color: "#86198f",
                border: "1px solid #f0abfc",
                borderRadius: 10,
                padding: "8px 14px",
                fontSize: 13,
                fontWeight: 800,
              }}
            >
              Open Reports →
            </Link>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <button
              type="button"
              onClick={() => setSelectedDate((d) => shiftISO(d, -1))}
              style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 8, padding: "6px 10px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}
            >
              ←
            </button>
            <input
              type="date"
              value={selectedDate}
              onChange={(e) => e.target.value && setSelectedDate(e.target.value)}
              style={{ border: "1px solid #cbd5e1", borderRadius: 8, padding: "5px 10px", fontSize: 12.5, fontWeight: 600 }}
            />
            {selectedDate !== todayStr && (
              <button
                type="button"
                onClick={() => setSelectedDate(todayStr)}
                style={{ border: `1px solid ${ACCENT}`, background: "#fdf4ff", color: "#86198f", borderRadius: 8, padding: "6px 10px", fontSize: 12, fontWeight: 700, cursor: "pointer" }}
              >
                Today
              </button>
            )}
            <button
              type="button"
              onClick={() => setSelectedDate((d) => shiftISO(d, 1))}
              style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 8, padding: "6px 10px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}
            >
              →
            </button>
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

        {/* Store Pulse Strip */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(215px, 1fr))", gap: 12 }}>
          {pulseCards.map((c) => {
            const card = (
              <div
                style={{
                  background: "#fff",
                  border: "1px solid #e2e8f0",
                  borderRadius: 15,
                  padding: "16px 18px",
                  boxShadow: "0 1px 3px rgba(15, 23, 42, 0.04)",
                  height: "100%",
                  display: "grid",
                  gap: 6,
                }}
              >
                <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>{c.label}</div>
                <div style={{ fontSize: 23, fontWeight: 800, color: c.color }}>{c.value}</div>
                <div style={{ fontSize: 11.5, color: "#64748b" }}>{c.sub}</div>
              </div>
            );
            return c.to.startsWith("#") ? (
              <a key={c.label} href={c.to} style={{ textDecoration: "none" }}>{card}</a>
            ) : (
              <Link key={c.label} to={c.to} style={{ textDecoration: "none" }}>{card}</Link>
            );
          })}
        </div>

        {/* Low-Stock Restock Strip */}
        {lowStockAlerts.length > 0 && (
          <div
            style={{
              background: "#fff",
              border: "1px solid #fde68a",
              borderRadius: 14,
              padding: "12px 16px",
              display: "grid",
              gap: 9,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
              <span style={{ fontSize: 13, fontWeight: 800, color: "#92400e" }}>
                🔔 Restock Needed ({summary.low_stock_skus_count} SKUs at or below threshold)
              </span>
              <Link to={`${basePrefix}/products`} style={{ fontSize: 12, fontWeight: 800, color: "#86198f", textDecoration: "none" }}>
                Open Catalog →
              </Link>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              {lowStockAlerts.map((item) => (
                <Link
                  key={item.sku}
                  to={`${basePrefix}/products`}
                  style={{
                    textDecoration: "none",
                    background: item.stock_qty <= 0 ? "#fef2f2" : "#fffbeb",
                    border: `1px solid ${item.stock_qty <= 0 ? "#fecaca" : "#fde68a"}`,
                    color: item.stock_qty <= 0 ? "#b91c1c" : "#92400e",
                    borderRadius: 999,
                    padding: "5px 12px",
                    fontSize: 12,
                    fontWeight: 700,
                  }}
                >
                  {item.title}{item.variant_label ? ` (${item.variant_label})` : ""} — {item.stock_qty} left
                </Link>
              ))}
            </div>
          </div>
        )}

        {/* Today's Store Register (Daily Ledger) */}
        <div
          id="store-register"
          style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}
        >
          <div
            style={{
              padding: "16px 18px",
              borderBottom: "1px solid #e2e8f0",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
            }}
          >
            <div>
              <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800, color: "#0f172a" }}>
                📒 Today's Store Register ({selectedDate})
              </h3>
              <div style={{ fontSize: 12, color: "#64748b", marginTop: 2 }}>
                Live chronological checkout &amp; order register • Billed {formatMoney(ledgerTotals.total_billed)}
              </div>
            </div>

            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {LEDGER_FILTERS.map((f) => {
                const active = filter === f.key;
                return (
                  <button
                    key={f.key}
                    type="button"
                    onClick={() => setFilter(f.key)}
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
          </div>

          {loading ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading store register...</div>
          ) : filteredLedger.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>
              No store orders recorded for {selectedDate} under this filter.
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "10px 14px" }}>Time</th>
                    <th style={{ padding: "10px 14px" }}>Order #</th>
                    <th style={{ padding: "10px 14px" }}>Customer</th>
                    <th style={{ padding: "10px 14px" }}>Channel / Type</th>
                    <th style={{ padding: "10px 14px" }}>Items</th>
                    <th style={{ padding: "10px 14px" }}>Status</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Billed</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Paid</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Balance Due</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredLedger.map((row) => {
                    const st = STATUS_BADGES[row.status] || STATUS_BADGES.pending;
                    const nextAct = NEXT_STATUS_ACTION[row.status];
                    const canPay = Number(row.balance_due || 0) > 0 && !["cancelled", "returned"].includes(row.status);
                    return (
                      <tr key={row.order_id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                        <td style={{ padding: "11px 14px", color: "#475569", fontWeight: 600, whiteSpace: "nowrap" }}>{row.time}</td>
                        <td style={{ padding: "11px 14px", fontWeight: 800, color: "#0f172a", whiteSpace: "nowrap" }}>{row.order_number}</td>
                        <td style={{ padding: "11px 14px" }}>
                          <div style={{ fontWeight: 700, color: "#0f172a" }}>{row.customer_name}</div>
                          {row.customer_code && <div style={{ fontSize: 11, color: "#86198f", fontWeight: 700 }}>{row.customer_code}</div>}
                        </td>
                        <td style={{ padding: "11px 14px", fontSize: 12, color: "#475569" }}>
                          <div style={{ fontWeight: 700, color: "#0f172a" }}>{row.source_label}</div>
                          <div style={{ fontSize: 11 }}>{row.order_type_label} • {row.payment_method_label}</div>
                        </td>
                        <td style={{ padding: "11px 14px", color: "#334155", maxWidth: 230 }}>{row.items_summary}</td>
                        <td style={{ padding: "11px 14px" }}>
                          <span style={{ fontSize: 11, fontWeight: 700, background: st.bg, color: st.color, padding: "3px 9px", borderRadius: 999 }}>
                            {st.label}
                          </span>
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 700 }}>{formatMoney(row.billed_amount)}</td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 700, color: "#047857" }}>{formatMoney(row.amount_paid)}</td>
                        <td style={{ padding: "11px 14px", textAlign: "right", fontWeight: 700, color: row.balance_due > 0 ? "#b45309" : "#64748b" }}>
                          {formatMoney(row.balance_due)}
                        </td>
                        <td style={{ padding: "11px 14px", textAlign: "right", whiteSpace: "nowrap" }}>
                          <div style={{ display: "inline-flex", gap: 5 }}>
                            {canPay && (
                              <button
                                type="button"
                                disabled={busyId === row.order_id}
                                onClick={() => handleMarkPaid(row)}
                                style={{ border: "1px solid #a7f3d0", background: "#ecfdf5", color: "#047857", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 800, cursor: "pointer" }}
                              >
                                Mark Paid
                              </button>
                            )}
                            {nextAct && (
                              <button
                                type="button"
                                disabled={busyId === row.order_id}
                                onClick={() => handleAdvanceStatus(row, nextAct.status)}
                                style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 6, padding: "4px 8px", fontSize: 11, fontWeight: 800, cursor: "pointer" }}
                              >
                                {nextAct.label}
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot>
                  <tr style={{ background: "#fdf4ff", borderTop: "2px solid #f0abfc", fontWeight: 800, fontSize: 13 }}>
                    <td colSpan={6} style={{ padding: "12px 14px", color: "#240729" }}>
                      Totals ({filteredLedger.length} {filteredLedger.length === 1 ? "order" : "orders"})
                    </td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#0f172a" }}>{formatMoney(filteredTotals.billed)}</td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#047857" }}>{formatMoney(filteredTotals.collected)}</td>
                    <td style={{ padding: "12px 14px", textAlign: "right", color: "#b45309" }}>{formatMoney(filteredTotals.due)}</td>
                    <td />
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
        </div>
      </div>
    </Layout>
  );
}
