import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { retailApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

export default function RetailCustomers({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const [customers, setCustomers] = useState([]);
  const [summary, setSummary] = useState({ total_customers: 0, repeat_customers: 0, total_loyalty_points: 0 });
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  // Customer 360 Drawer
  const [selected360, setSelected360] = useState(null);
  const [drawerLoading, setDrawerLoading] = useState(false);

  // Add Customer Modal
  const [showAdd, setShowAdd] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({ full_name: "", phone: "", email: "", city: "", address: "", notes: "" });

  const loadCustomers = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = {};
      if (search.trim()) params.search = search.trim();
      const { data } = await retailApi.listCustomers(params);
      setCustomers(data?.results || []);
      if (data?.summary) setSummary(data.summary);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load retail customers.");
    } finally {
      setLoading(false);
    }
  }, [search]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  const open360Drawer = async (custId) => {
    setDrawerLoading(true);
    try {
      const { data } = await retailApi.getCustomer360(custId);
      setSelected360(data);
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not load Customer 360° profile.");
    } finally {
      setDrawerLoading(false);
    }
  };

  const handleAddCustomer = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      const { data } = await retailApi.createCustomer(form);
      setShowAdd(false);
      setForm({ full_name: "", phone: "", email: "", city: "", address: "", notes: "" });
      setToast(`Added ${data.full_name} (${data.customer_code}).`);
      setTimeout(() => setToast(""), 3000);
      await loadCustomers();
    } catch (err) {
      const d = err?.response?.data;
      setError(d?.full_name || d?.phone || d?.detail || "Could not add customer.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Layout
      title="Retail Customers & Loyalty Directory"
      subtitle="Customer 360° purchase history, return tracking, total spend, and loyalty points."
    >
      <div style={{ maxWidth: 1280, margin: "0 auto", padding: "4px 0 40px", display: "grid", gap: 16 }}>
        {/* KPI Strip */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 18px" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>Total Customers</div>
            <div style={{ fontSize: 22, fontWeight: 800, color: "#0f172a", marginTop: 6 }}>{summary.total_customers || 0}</div>
          </div>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 18px" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>Repeat Shoppers (2+ Orders)</div>
            <div style={{ fontSize: 22, fontWeight: 800, color: "#86198f", marginTop: 6 }}>{summary.repeat_customers || 0}</div>
          </div>
          <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "14px 18px" }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "#64748b" }}>Total Loyalty Points</div>
            <div style={{ fontSize: 22, fontWeight: 800, color: "#047857", marginTop: 6 }}>{summary.total_loyalty_points || 0}</div>
          </div>
        </div>

        {/* Search + CTA */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "12px 16px", display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
          <input
            type="text"
            placeholder="Search by customer code, name, phone, or city..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ flex: "1 1 280px", padding: "8px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }}
          />
          <button
            type="button"
            onClick={() => setShowAdd(true)}
            style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 10, padding: "9px 16px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}
          >
            + Add Customer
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

        {/* Customers Table */}
        <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: 16, overflow: "hidden" }}>
          {loading ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>Loading customers...</div>
          ) : customers.length === 0 ? (
            <div style={{ padding: 28, textAlign: "center", color: "#64748b", fontSize: 13 }}>No retail customers found.</div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ background: "#f8fafc", borderBottom: "1px solid #e2e8f0", textAlign: "left", color: "#475569", fontSize: 11.5 }}>
                    <th style={{ padding: "10px 14px" }}>Customer</th>
                    <th style={{ padding: "10px 14px" }}>Phone / City</th>
                    <th style={{ padding: "10px 14px" }}>Orders / Returns</th>
                    <th style={{ padding: "10px 14px" }}>Total Spent</th>
                    <th style={{ padding: "10px 14px" }}>Loyalty Pts</th>
                    <th style={{ padding: "10px 14px", textAlign: "right" }}>360° Profile</th>
                  </tr>
                </thead>
                <tbody>
                  {customers.map((c) => (
                    <tr key={c.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 800, color: "#0f172a" }}>{c.full_name}</div>
                        <div style={{ fontSize: 11.5, color: "#86198f", fontWeight: 700 }}>{c.customer_code}</div>
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <div style={{ fontWeight: 600 }}>{c.phone}</div>
                        <div style={{ fontSize: 11.5, color: "#64748b" }}>{c.city || "—"}</div>
                      </td>
                      <td style={{ padding: "12px 14px" }}>
                        <span style={{ fontWeight: 700, color: "#0f172a" }}>{c.orders_count} orders</span>
                        {c.returns_count > 0 && (
                          <span style={{ marginLeft: 8, fontSize: 11, fontWeight: 700, color: "#6b21a8", background: "#f3e8ff", padding: "2px 7px", borderRadius: 999 }}>
                            {c.returns_count} returns
                          </span>
                        )}
                      </td>
                      <td style={{ padding: "12px 14px", fontWeight: 800, color: "#047857" }}>
                        {formatMoney(c.total_spent)}
                      </td>
                      <td style={{ padding: "12px 14px", fontWeight: 800, color: "#86198f" }}>
                        ⭐ {c.loyalty_points}
                      </td>
                      <td style={{ padding: "12px 14px", textAlign: "right" }}>
                        <button
                          type="button"
                          onClick={() => open360Drawer(c.id)}
                          style={{ border: `1px solid ${ACCENT}`, background: "#fdf4ff", color: "#86198f", borderRadius: 8, padding: "6px 12px", fontSize: 12, fontWeight: 800, cursor: "pointer" }}
                        >
                          View 360° →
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

      {/* Add Customer Modal */}
      {showAdd && (
        <div onClick={() => setShowAdd(false)} style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.5)", zIndex: 1000, display: "grid", placeItems: "center", padding: 16 }}>
          <form onClick={(e) => e.stopPropagation()} onSubmit={handleAddCustomer} style={{ width: "100%", maxWidth: 460, background: "#fff", borderRadius: 16, padding: 22, display: "grid", gap: 11 }}>
            <h3 style={{ margin: 0, fontSize: 17, fontWeight: 800 }}>Add Retail Customer</h3>
            <input required placeholder="Full Name *" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            <input required placeholder="Phone * (03xx-xxxxxxx)" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <input placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
              <input placeholder="City" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            </div>
            <input placeholder="Delivery Address" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} style={{ padding: "9px 12px", borderRadius: 9, border: "1px solid #cbd5e1", fontSize: 13 }} />
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" onClick={() => setShowAdd(false)} style={{ border: "1px solid #cbd5e1", background: "#fff", borderRadius: 9, padding: "8px 14px", fontSize: 12.5, fontWeight: 700, cursor: "pointer" }}>Cancel</button>
              <button type="submit" disabled={saving} style={{ border: "none", background: ACCENT, color: "#240729", borderRadius: 9, padding: "8px 16px", fontSize: 13, fontWeight: 800, cursor: "pointer" }}>{saving ? "Saving..." : "Save Customer"}</button>
            </div>
          </form>
        </div>
      )}

      {/* Customer 360° Slide-Over Drawer */}
      {(drawerLoading || selected360) && (
        <div
          onClick={() => setSelected360(null)}
          style={{ position: "fixed", inset: 0, background: "rgba(15,23,42,0.45)", zIndex: 1000, display: "flex", justifyContent: "flex-end" }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{ width: "100%", maxWidth: 500, height: "100%", background: "#fff", padding: 22, overflowY: "auto", display: "grid", gap: 16, alignContent: "start", boxShadow: "-8px 0 30px rgba(15,23,42,0.16)" }}
          >
            {drawerLoading || !selected360 ? (
              <div style={{ padding: 24, color: "#64748b" }}>Loading Customer 360° profile...</div>
            ) : (
              <>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                  <div>
                    <span style={{ fontSize: 11.5, fontWeight: 800, color: "#86198f", background: "#fdf4ff", padding: "3px 9px", borderRadius: 999 }}>
                      {selected360.customer_code}
                    </span>
                    <h3 style={{ margin: "6px 0 2px", fontSize: 19, fontWeight: 800 }}>{selected360.full_name}</h3>
                    <div style={{ fontSize: 12.5, color: "#64748b" }}>
                      {[selected360.phone, selected360.city, selected360.email].filter(Boolean).join(" • ")}
                    </div>
                  </div>
                  <button type="button" onClick={() => setSelected360(null)} style={{ border: "none", background: "transparent", fontSize: 20, cursor: "pointer" }}>
                    ✕
                  </button>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8 }}>
                  <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 10, padding: 10 }}>
                    <div style={{ fontSize: 11, color: "#64748b", fontWeight: 700 }}>Total Spent</div>
                    <div style={{ fontSize: 16, fontWeight: 800, color: "#047857", marginTop: 3 }}>{formatMoney(selected360.total_spent)}</div>
                  </div>
                  <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 10, padding: 10 }}>
                    <div style={{ fontSize: 11, color: "#64748b", fontWeight: 700 }}>Orders / Returns</div>
                    <div style={{ fontSize: 16, fontWeight: 800, color: "#0f172a", marginTop: 3 }}>
                      {selected360.orders_count} / {selected360.returns_count}
                    </div>
                  </div>
                  <div style={{ background: "#fdf4ff", border: "1px solid #f0abfc", borderRadius: 10, padding: 10 }}>
                    <div style={{ fontSize: 11, color: "#86198f", fontWeight: 700 }}>Loyalty Points</div>
                    <div style={{ fontSize: 16, fontWeight: 800, color: "#86198f", marginTop: 3 }}>⭐ {selected360.loyalty_points}</div>
                  </div>
                </div>

                {selected360.address && (
                  <div style={{ fontSize: 12.5, color: "#475569", background: "#f8fafc", padding: "9px 12px", borderRadius: 9 }}>
                    <strong>Address:</strong> {selected360.address}
                  </div>
                )}

                <div style={{ display: "grid", gap: 8 }}>
                  <h4 style={{ margin: 0, fontSize: 14, fontWeight: 800 }}>Order History ({selected360.orders?.length || 0})</h4>
                  {(selected360.orders || []).length === 0 ? (
                    <div style={{ fontSize: 12.5, color: "#64748b" }}>No orders recorded yet.</div>
                  ) : (
                    selected360.orders.map((o) => (
                      <div key={o.id} style={{ border: "1px solid #e2e8f0", borderRadius: 11, padding: "10px 12px", display: "grid", gap: 4 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 800, fontSize: 13 }}>
                          <span>{o.order_number}</span>
                          <span style={{ color: "#047857" }}>{formatMoney(o.total_amount)}</span>
                        </div>
                        <div style={{ fontSize: 11.5, color: "#64748b" }}>
                          {o.status_label} • {o.payment_method_label} ({o.payment_status_label})
                        </div>
                        {(o.items || []).map((it) => (
                          <div key={it.id} style={{ fontSize: 12, color: "#334155" }}>
                            • {it.quantity}× {it.item_title}{it.variant_label ? ` (${it.variant_label})` : ""}
                          </div>
                        ))}
                      </div>
                    ))
                  )}
                </div>

                {(selected360.returns || []).length > 0 && (
                  <div style={{ display: "grid", gap: 8 }}>
                    <h4 style={{ margin: 0, fontSize: 14, fontWeight: 800 }}>Returns ({selected360.returns.length})</h4>
                    {selected360.returns.map((r) => (
                      <div key={r.id} style={{ border: "1px solid #e9d5ff", background: "#faf5ff", borderRadius: 11, padding: "10px 12px", fontSize: 12.5 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 800, color: "#6b21a8" }}>
                          <span>{r.return_number} (Order {r.order_number})</span>
                          <span>Refund {formatMoney(r.refund_amount)}</span>
                        </div>
                        <div style={{ fontSize: 11.5, color: "#475569", marginTop: 3 }}>
                          {r.reason} • {r.restock_items ? "Restocked" : "Not restocked"}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </Layout>
  );
}
