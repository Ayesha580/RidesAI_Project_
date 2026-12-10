import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  FiArrowRight,
  FiCheckCircle,
  FiColumns,
  FiList,
  FiLock,
  FiPlus,
  FiRefreshCw,
  FiSend,
  FiX,
} from "react-icons/fi";
import OwnerLayout from "../components/OwnerLayout";
import { useAuth } from "../../context/AuthContext";
import { errorText } from "../../api/axiosClient";
import {
  advanceDispatchTicket,
  createDispatchTicket,
  listDispatchTickets,
} from "../../api/dispatchApi";
import "../../styles/dispatch.css";

const DEPT_FILTERS = [
  { key: "all", label: "All Departments" },
  { key: "kitchen", label: "Kitchen" },
  { key: "pharmacy", label: "Pharmacy" },
  { key: "counter", label: "Counter" },
  { key: "reception", label: "Reception" },
  { key: "delivery", label: "Delivery" },
  { key: "lab", label: "Lab" },
  { key: "billing", label: "Billing" },
];

const COLUMNS = [
  { key: "pending", title: "Pending", actionLabel: "Start Preparing" },
  { key: "preparing", title: "Preparing", actionLabel: "Mark Ready for Pickup" },
  { key: "ready_for_pickup", title: "Ready for Pickup", actionLabel: "Mark Collected" },
  { key: "collected", title: "Collected", actionLabel: null },
];

const STATUS_BADGE_MAP = {
  pending: "Pending",
  preparing: "Preparing",
  ready_for_pickup: "Ready for Pickup",
  collected: "Collected",
  cancelled: "Cancelled",
};

export default function OwnerDispatchPage() {
  const { user } = useAuth();
  const isEnabled = Boolean(user?.is_superuser || user?.feature_flags?.zero_wait_dispatch);

  const [tickets, setTickets] = useState([]);
  const [counts, setCounts] = useState({
    pending: 0,
    preparing: 0,
    ready_for_pickup: 0,
    collected: 0,
    collected_today: 0,
    urgent: 0,
    total: 0,
  });
  const [deptFilter, setDeptFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [viewMode, setViewMode] = useState("board");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [toast, setToast] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    source_department: "counter",
    target_department: "kitchen",
    customer_name: "",
    customer_phone: "",
    items_summary: "",
    priority: "normal",
    notes: "",
    reference_code: "",
  });

  const showToast = useCallback((msg) => {
    setToast(msg);
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(""), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const loadTickets = useCallback(async () => {
    if (!isEnabled) {
      setLoading(false);
      return;
    }
    try {
      const params = {};
      if (deptFilter !== "all") params.target_department = deptFilter;
      if (search.trim()) params.search = search.trim();
      const data = await listDispatchTickets(params);
      setTickets(data.results || []);
      setCounts((prev) => ({ ...prev, ...(data.counts || {}) }));
    } catch (err) {
      showToast(errorText(err, "Could not load dispatch tickets."));
    } finally {
      setLoading(false);
    }
  }, [isEnabled, deptFilter, search, showToast]);

  useEffect(() => {
    loadTickets();
  }, [loadTickets]);

  useEffect(() => {
    if (!isEnabled || !autoRefresh) return undefined;
    const id = setInterval(() => {
      loadTickets();
    }, 10000);
    return () => clearInterval(id);
  }, [isEnabled, autoRefresh, loadTickets]);

  const handleAdvance = async (ticket, nextStatus = null) => {
    setBusyId(ticket.id);
    try {
      const payload = nextStatus ? { status: nextStatus } : {};
      await advanceDispatchTicket(ticket.id, payload);
      showToast(`${ticket.ticket_code} moved to ${STATUS_BADGE_MAP[nextStatus] || "next stage"}.`);
      await loadTickets();
    } catch (err) {
      showToast(errorText(err, "Failed to update ticket status."));
    } finally {
      setBusyId(null);
    }
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!form.items_summary.trim()) {
      showToast("Please enter items or request details.");
      return;
    }
    setSaving(true);
    try {
      const created = await createDispatchTicket(form);
      showToast(`Created dispatch ticket ${created.ticket_code}`);
      setModalOpen(false);
      setForm({
        source_department: "counter",
        target_department: "kitchen",
        customer_name: "",
        customer_phone: "",
        items_summary: "",
        priority: "normal",
        notes: "",
        reference_code: "",
      });
      await loadTickets();
    } catch (err) {
      showToast(errorText(err, "Could not create dispatch ticket."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <OwnerLayout
      title="Zero-Wait Dispatch Board"
      subtitle="Route live requests instantly across Kitchen, Pharmacy, Counter, Reception, and Delivery without waiting."
      action={
        isEnabled ? (
          <button type="button" className="rd-btn rd-btn-primary" onClick={() => setModalOpen(true)}>
            <FiPlus size={16} /> New Dispatch
          </button>
        ) : null
      }
    >
      {!isEnabled ? (
        <div className="rd-gate-card">
          <FiLock size={34} color="#a94acb" />
          <h2 style={{ margin: 0, fontFamily: "Space Grotesk, sans-serif" }}>
            Zero-Wait Dispatch Unavailable in Your Region
          </h2>
          <p style={{ margin: 0, color: "#6b6377", lineHeight: 1.6 }}>
            Cross-department live dispatch & voice order editing are enabled for UK and USA business plans, or when
            unlocked by your Rides AI SuperAdmin.
          </p>
          <Link to="/owner/settings?tab=billing" className="rd-btn rd-btn-primary" style={{ textDecoration: "none" }}>
            View Plans & Settings
          </Link>
        </div>
      ) : (
        <div className="rd-page">
          {/* KPI Strip */}
          <div className="rd-kpi-grid">
            <div className="rd-kpi-card">
              <span className="rd-kpi-label">Pending</span>
              <span className="rd-kpi-val">{counts.pending ?? 0}</span>
              <span className="rd-kpi-sub">Waiting to start</span>
            </div>
            <div className="rd-kpi-card">
              <span className="rd-kpi-label">Preparing</span>
              <span className="rd-kpi-val">{counts.preparing ?? 0}</span>
              <span className="rd-kpi-sub">In progress across depts</span>
            </div>
            <div className="rd-kpi-card">
              <span className="rd-kpi-label">Ready for Pickup</span>
              <span className="rd-kpi-val" style={{ color: "#a94acb" }}>{counts.ready_for_pickup ?? 0}</span>
              <span className="rd-kpi-sub">Urgent active: {counts.urgent ?? 0}</span>
            </div>
            <div className="rd-kpi-card">
              <span className="rd-kpi-label">Collected Today</span>
              <span className="rd-kpi-val" style={{ color: "#15803d" }}>{counts.collected_today ?? counts.collected ?? 0}</span>
              <span className="rd-kpi-sub">Completed handoffs</span>
            </div>
          </div>

          {/* Controls */}
          <div className="rd-controls-bar">
            <div className="rd-dept-pills">
              {DEPT_FILTERS.map((d) => (
                <button
                  key={d.key}
                  type="button"
                  className={`rd-pill ${deptFilter === d.key ? "is-active" : ""}`}
                  onClick={() => setDeptFilter(d.key)}
                >
                  {d.label}
                </button>
              ))}
            </div>

            <div className="rd-toolbar-right">
              <input
                type="search"
                className="rd-search"
                placeholder="Search code, customer, items..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <button
                type="button"
                className={`rd-btn ${autoRefresh ? "rd-btn-active" : ""}`}
                onClick={() => setAutoRefresh((v) => !v)}
              >
                <FiRefreshCw size={14} /> {autoRefresh ? "Auto: ON" : "Auto: OFF"}
              </button>
              <button
                type="button"
                className="rd-btn"
                onClick={() => setViewMode((v) => (v === "board" ? "list" : "board"))}
              >
                {viewMode === "board" ? (
                  <>
                    <FiList size={14} /> List View
                  </>
                ) : (
                  <>
                    <FiColumns size={14} /> Board View
                  </>
                )}
              </button>
            </div>
          </div>

          {loading ? (
            <div className="rd-kpi-card">Loading live dispatch board...</div>
          ) : viewMode === "board" ? (
            <div className="rd-board">
              {COLUMNS.map((col) => {
                const colItems = tickets.filter((t) => t.status === col.key);
                return (
                  <div key={col.key} className="rd-col">
                    <div className="rd-col-head">
                      <span className="rd-col-title">{col.title}</span>
                      <span className="rd-col-count">{colItems.length}</span>
                    </div>

                    {colItems.length === 0 ? (
                      <div style={{ fontSize: 12.5, color: "#898493", textAlign: "center", padding: "24px 8px" }}>
                        No tickets in {col.title}
                      </div>
                    ) : (
                      colItems.map((ticket) => (
                        <div
                          key={ticket.id}
                          className={`rd-card ${ticket.priority === "urgent" ? "is-urgent" : ""}`}
                        >
                          <div className="rd-card-top">
                            <span className="rd-code">{ticket.ticket_code}</span>
                            <div style={{ display: "flex", gap: 4 }}>
                              {ticket.priority === "urgent" && (
                                <span className="rd-badge rd-badge-urgent">Urgent</span>
                              )}
                              <span className="rd-badge rd-badge-dept">{ticket.target_department}</span>
                            </div>
                          </div>

                          <div className="rd-route-line">
                            <span>{ticket.source_department}</span>
                            <FiArrowRight size={12} />
                            <strong>{ticket.target_department}</strong>
                            {ticket.reference_code && <span>• #{ticket.reference_code}</span>}
                          </div>

                          <div className="rd-items">{ticket.items_summary || "General dispatch"}</div>

                          {(ticket.customer_name || ticket.customer_phone) && (
                            <div className="rd-meta">
                              {ticket.customer_name || "Customer"}{" "}
                              {ticket.customer_phone ? `(${ticket.customer_phone})` : ""}
                            </div>
                          )}

                          {ticket.notes && <div className="rd-notes">{ticket.notes}</div>}

                          <div className="rd-card-actions">
                            {col.actionLabel && (
                              <button
                                type="button"
                                className="rd-btn rd-btn-primary rd-btn-sm"
                                disabled={busyId === ticket.id}
                                onClick={() => handleAdvance(ticket)}
                              >
                                <FiCheckCircle size={13} /> {col.actionLabel}
                              </button>
                            )}
                            {ticket.status !== "collected" && ticket.status !== "cancelled" && (
                              <button
                                type="button"
                                className="rd-btn rd-btn-sm"
                                disabled={busyId === ticket.id}
                                onClick={() => handleAdvance(ticket, "cancelled")}
                              >
                                Cancel
                              </button>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="rd-table-wrap">
              <table className="rd-table">
                <thead>
                  <tr>
                    <th>Ticket</th>
                    <th>Route</th>
                    <th>Customer</th>
                    <th>Items / Summary</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {tickets.length === 0 ? (
                    <tr>
                      <td colSpan={6} style={{ textAlign: "center", color: "#898493", padding: 28 }}>
                        No dispatch tickets match your filters.
                      </td>
                    </tr>
                  ) : (
                    tickets.map((t) => (
                      <tr key={t.id}>
                        <td>
                          <strong>{t.ticket_code}</strong>{" "}
                          {t.priority === "urgent" && <span className="rd-badge rd-badge-urgent">Urgent</span>}
                        </td>
                        <td>
                          {t.source_department} → <strong>{t.target_department}</strong>
                        </td>
                        <td>
                          {t.customer_name || "—"}
                          {t.customer_phone ? <div style={{ fontSize: 12, color: "#7c7587" }}>{t.customer_phone}</div> : null}
                        </td>
                        <td>{t.items_summary}</td>
                        <td>
                          <span className="rd-badge rd-badge-dept">{STATUS_BADGE_MAP[t.status] || t.status}</span>
                        </td>
                        <td>
                          {t.status !== "collected" && t.status !== "cancelled" ? (
                            <button
                              type="button"
                              className="rd-btn rd-btn-primary rd-btn-sm"
                              disabled={busyId === t.id}
                              onClick={() => handleAdvance(t)}
                            >
                              Advance Stage
                            </button>
                          ) : (
                            <span style={{ color: "#898493", fontSize: 12 }}>Closed</span>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* New Dispatch Modal */}
      {modalOpen && (
        <div className="rd-modal-backdrop" role="dialog" aria-modal="true">
          <form className="rd-modal" onSubmit={handleCreate}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0, fontFamily: "Space Grotesk, sans-serif" }}>Create Cross-Department Dispatch</h3>
              <button type="button" className="rd-btn rd-btn-sm" onClick={() => setModalOpen(false)}>
                <FiX size={15} />
              </button>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="rd-field">
                <label>From Department</label>
                <select
                  value={form.source_department}
                  onChange={(e) => setForm({ ...form, source_department: e.target.value })}
                >
                  <option value="counter">Counter</option>
                  <option value="reception">Reception</option>
                  <option value="voice_agent">Voice Agent</option>
                  <option value="kitchen">Kitchen</option>
                  <option value="pharmacy">Pharmacy</option>
                  <option value="billing">Billing</option>
                </select>
              </div>
              <div className="rd-field">
                <label>To Department</label>
                <select
                  value={form.target_department}
                  onChange={(e) => setForm({ ...form, target_department: e.target.value })}
                >
                  <option value="kitchen">Kitchen</option>
                  <option value="pharmacy">Pharmacy</option>
                  <option value="counter">Counter</option>
                  <option value="reception">Reception</option>
                  <option value="delivery">Delivery</option>
                  <option value="lab">Lab</option>
                  <option value="billing">Billing</option>
                </select>
              </div>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="rd-field">
                <label>Customer Name</label>
                <input
                  value={form.customer_name}
                  onChange={(e) => setForm({ ...form, customer_name: e.target.value })}
                  placeholder="Optional"
                />
              </div>
              <div className="rd-field">
                <label>Customer Phone</label>
                <input
                  value={form.customer_phone}
                  onChange={(e) => setForm({ ...form, customer_phone: e.target.value })}
                  placeholder="03001234567"
                />
              </div>
            </div>

            <div className="rd-field">
              <label>Items / Request Summary *</label>
              <textarea
                rows={2}
                required
                value={form.items_summary}
                onChange={(e) => setForm({ ...form, items_summary: e.target.value })}
                placeholder="e.g. 2x Zinger Burger, 1x Fries — Pack ready for counter pickup"
              />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="rd-field">
                <label>Priority</label>
                <select
                  value={form.priority}
                  onChange={(e) => setForm({ ...form, priority: e.target.value })}
                >
                  <option value="normal">Normal</option>
                  <option value="urgent">Urgent</option>
                </select>
              </div>
              <div className="rd-field">
                <label>Order / Ref Code</label>
                <input
                  value={form.reference_code}
                  onChange={(e) => setForm({ ...form, reference_code: e.target.value })}
                  placeholder="e.g. ORD-1004"
                />
              </div>
            </div>

            <div className="rd-field">
              <label>Notes</label>
              <input
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
                placeholder="Extra napkins, allergy note, gate info..."
              />
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 4 }}>
              <button type="button" className="rd-btn" onClick={() => setModalOpen(false)}>
                Cancel
              </button>
              <button type="submit" className="rd-btn rd-btn-primary" disabled={saving}>
                <FiSend size={14} /> {saving ? "Dispatching..." : "Create Dispatch"}
              </button>
            </div>
          </form>
        </div>
      )}

      {toast && <div className="rd-toast">{toast}</div>}
    </OwnerLayout>
  );
}
