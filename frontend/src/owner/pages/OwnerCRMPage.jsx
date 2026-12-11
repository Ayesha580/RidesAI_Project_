import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FiCheckCircle, FiEdit3, FiLock, FiPlus, FiStar, FiX } from "react-icons/fi";
import OwnerLayout from "../components/OwnerLayout";
import { useAuth } from "../../context/AuthContext";
import { errorText } from "../../api/axiosClient";
import {
  completeCRMFollowUp,
  createCRMFollowUp,
  getCRMSummary,
  listCRMFollowUps,
  listCRMProfiles,
  updateCRMProfile,
  upsertCRMProfile,
} from "../../api/crmEmsApi";
import "../../styles/crmEms.css";

const SEGMENTS = [
  { key: "all", label: "All Customers" },
  { key: "vip", label: "VIP" },
  { key: "wholesale", label: "Wholesale" },
  { key: "at_risk", label: "At Risk" },
  { key: "regular", label: "Regular" },
];

const CURRENCY_BY_COUNTRY = {
  GB: { symbol: "£", decimals: 2 },
  US: { symbol: "$", decimals: 2 },
  PK: { symbol: "Rs. ", decimals: 0 },
};

function formatMoney(amount, country) {
  const code = String(country || "US").trim().toUpperCase();
  const cfg = CURRENCY_BY_COUNTRY[code] || CURRENCY_BY_COUNTRY.US;
  const num = Number(amount || 0);
  const formatted = num.toLocaleString(undefined, {
    minimumFractionDigits: cfg.decimals,
    maximumFractionDigits: cfg.decimals,
  });
  return `${cfg.symbol}${formatted}`;
}

export default function OwnerCRMPage() {
  const { user } = useAuth();
  const flagEnabled = Boolean(user?.is_superuser || user?.feature_flags?.crm_addon);
  const toggleEnabled = Boolean(user?.is_superuser || (user?.module_toggles?.crm_enabled ?? true));
  const isEnabled = flagEnabled && toggleEnabled;

  const [summary, setSummary] = useState({
    vip_count: 0,
    pending_followups: 0,
    overdue_followups: 0,
    total_tagged: 0,
    repeat_customers: 0,
  });
  const [profiles, setProfiles] = useState([]);
  const [followups, setFollowups] = useState([]);
  const [segmentFilter, setSegmentFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState("");

  const [editModal, setEditModal] = useState(null);
  const [profileForm, setProfileForm] = useState({
    customer_name: "",
    customer_phone: "",
    customer_email: "",
    segment: "regular",
    tags: "",
    internal_notes: "",
  });

  const [fuModalOpen, setFuModalOpen] = useState(false);
  const [fuForm, setFuForm] = useState({
    customer_name: "",
    customer_phone: "",
    title: "",
    due_at: "",
    assigned_to: "",
    notes: "",
  });

  const showToast = useCallback((msg) => setToast(msg), []);
  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(""), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const loadAll = useCallback(async () => {
    if (!isEnabled) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [sum, profs, fus] = await Promise.all([
        getCRMSummary(),
        listCRMProfiles({ segment: segmentFilter, search: search.trim() || undefined }),
        listCRMFollowUps(),
      ]);
      setSummary(sum || {});
      setProfiles(profs);
      setFollowups(fus);
    } catch (err) {
      showToast(errorText(err, "Could not load CRM data."));
    } finally {
      setLoading(false);
    }
  }, [isEnabled, segmentFilter, search, showToast]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const openProfileModal = (prof = null) => {
    if (prof) {
      setEditModal(prof);
      setProfileForm({
        customer_id: prof.customer_id || null,
        customer_name: prof.customer_name || "",
        customer_phone: prof.customer_phone || "",
        customer_email: prof.customer_email || "",
        segment: prof.segment || "regular",
        tags: Array.isArray(prof.tags) ? prof.tags.join(", ") : "",
        internal_notes: prof.internal_notes || "",
      });
    } else {
      setEditModal({ isNew: true });
      setProfileForm({
        customer_id: null,
        customer_name: "",
        customer_phone: "",
        customer_email: "",
        segment: "regular",
        tags: "",
        internal_notes: "",
      });
    }
  };

  const openFollowUpModalFor = (prof = null) => {
    setFuForm({
      crm_profile_id: prof?.id || null,
      customer_name: prof?.customer_name || "",
      customer_phone: prof?.customer_phone || "",
      title: "",
      due_at: "",
      assigned_to: "",
      notes: "",
    });
    setFuModalOpen(true);
  };

  const toggleVipQuick = async (prof) => {
    const nextSeg = prof.segment === "vip" ? "regular" : "vip";
    const profileId = prof?.id != null && prof.id !== "null" ? Number(prof.id) : NaN;
    try {
      if (Number.isFinite(profileId) && profileId > 0) {
        await updateCRMProfile(profileId, { segment: nextSeg });
      } else {
        await upsertCRMProfile({
          customer_id: prof.customer_id || undefined,
          customer_name: prof.customer_name || "",
          customer_phone: prof.customer_phone,
          segment: nextSeg,
          tags: Array.isArray(prof.tags) ? prof.tags : [],
          internal_notes: prof.internal_notes || "",
        });
      }
      showToast(nextSeg === "vip" ? `${prof.customer_name || prof.customer_phone} marked VIP.` : "Updated to Regular.");
      await loadAll();
    } catch (err) {
      showToast(errorText(err, "Failed to update VIP status."));
    }
  };

  const saveProfile = async (e) => {
    e.preventDefault();
    try {
      const payload = {
        ...profileForm,
        tags: profileForm.tags
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      };
      const editId = editModal?.id != null && editModal.id !== "null" ? Number(editModal.id) : NaN;
      if (Number.isFinite(editId) && editId > 0) {
        await updateCRMProfile(editId, payload);
        showToast("Customer CRM profile updated.");
      } else {
        await upsertCRMProfile(payload);
        showToast("Customer profile saved.");
      }
      setEditModal(null);
      await loadAll();
    } catch (err) {
      showToast(errorText(err, "Could not save profile."));
    }
  };

  const submitFollowUp = async (e) => {
    e.preventDefault();
    try {
      await createCRMFollowUp(fuForm);
      showToast("Follow-up reminder scheduled.");
      setFuModalOpen(false);
      setFuForm({ customer_name: "", customer_phone: "", title: "", due_at: "", assigned_to: "", notes: "" });
      await loadAll();
    } catch (err) {
      showToast(errorText(err, "Could not create follow-up."));
    }
  };

  const markFollowUpDone = async (id) => {
    try {
      await completeCRMFollowUp(id);
      showToast("Follow-up completed.");
      await loadAll();
    } catch (err) {
      showToast(errorText(err, "Could not complete follow-up."));
    }
  };

  return (
    <OwnerLayout
      title="Customer CRM & Follow-Ups"
      subtitle="Segment VIPs, add relationship tags & private notes, and stay ahead of customer follow-ups."
      action={
        isEnabled ? (
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="rcm-btn" onClick={() => openFollowUpModalFor(null)}>
              <FiPlus size={15} /> New Follow-Up
            </button>
            <button type="button" className="rcm-btn rcm-btn-primary" onClick={() => openProfileModal(null)}>
              <FiPlus size={15} /> Tag Customer
            </button>
          </div>
        ) : null
      }
    >
      {!isEnabled ? (
        <div className="rcm-gate">
          <FiLock size={34} color="#a94acb" />
          <h2 style={{ margin: 0, fontFamily: "Space Grotesk, sans-serif" }}>
            {!flagEnabled ? "CRM Add-On Not Available in Your Region" : "CRM Module Is Turned Off"}
          </h2>
          <p style={{ margin: 0, color: "#6b6377", lineHeight: 1.6 }}>
            {!flagEnabled
              ? "Modular CRM & EMS Add-Ons are enabled by default for UK and USA accounts, or when unlocked by SuperAdmin."
              : "You turned off the CRM module in Settings. Re-enable it anytime in Modular Add-Ons."}
          </p>
          <Link
            to={!flagEnabled ? "/owner/settings?tab=billing" : "/owner/settings?tab=modules"}
            className="rcm-btn rcm-btn-primary"
            style={{ textDecoration: "none" }}
          >
            {!flagEnabled ? "View Plans & Settings" : "Open Modular Add-Ons Settings"}
          </Link>
        </div>
      ) : (
        <div className="rcm-page">
          <div className="rcm-kpi-grid">
            <div className="rcm-kpi">
              <span className="rcm-kpi-label">VIP Customers</span>
              <span className="rcm-kpi-val" style={{ color: "#a21caf" }}>{summary.vip_count ?? 0}</span>
              <span className="rcm-kpi-sub">Repeat buyers: {summary.repeat_customers ?? 0}</span>
            </div>
            <div className="rcm-kpi">
              <span className="rcm-kpi-label">Pending Follow-Ups</span>
              <span className="rcm-kpi-val">{summary.pending_followups ?? 0}</span>
              <span className="rcm-kpi-sub">Open action reminders</span>
            </div>
            <div className="rcm-kpi">
              <span className="rcm-kpi-label">Overdue</span>
              <span className="rcm-kpi-val" style={{ color: summary.overdue_followups ? "#be123c" : "#292331" }}>
                {summary.overdue_followups ?? 0}
              </span>
              <span className="rcm-kpi-sub">Needs attention today</span>
            </div>
            <div className="rcm-kpi">
              <span className="rcm-kpi-label">Total Customers</span>
              <span className="rcm-kpi-val">{summary.total_customers ?? profiles.length ?? 0}</span>
              <span className="rcm-kpi-sub">Tagged / profiled: {summary.total_tagged ?? 0}</span>
            </div>
          </div>

          <div className="rcm-grid-two">
            <section className="rcm-card">
              <div className="rcm-card-head">
                <h2 className="rcm-card-title">Customer VIP &amp; Tags Directory</h2>
                <input
                  type="search"
                  className="rcm-input"
                  placeholder="Search name, phone, notes..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>

              <div className="rcm-pills">
                {SEGMENTS.map((seg) => (
                  <button
                    key={seg.key}
                    type="button"
                    className={`rcm-pill ${segmentFilter === seg.key ? "is-active" : ""}`}
                    onClick={() => setSegmentFilter(seg.key)}
                  >
                    {seg.label}
                  </button>
                ))}
              </div>

              {loading ? (
                <div>Loading customer profiles...</div>
              ) : (
                <div className="rcm-table-wrap">
                  <table className="rcm-table">
                    <thead>
                      <tr>
                        <th>Customer</th>
                        <th>Segment</th>
                        <th>Tags &amp; Notes</th>
                        <th>Orders</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {profiles.length === 0 ? (
                        <tr>
                          <td colSpan={5} style={{ textAlign: "center", color: "#898493", padding: 24 }}>
                            No CRM profiles found. Click "Tag Customer" to add one.
                          </td>
                        </tr>
                      ) : (
                        profiles.map((p) => (
                          <tr key={p.id || `cust-${p.customer_id || p.customer_phone}`}>
                            <td>
                              <strong>{p.customer_name || "Customer"}</strong>
                              <div style={{ fontSize: 12, color: "#7c7587" }}>{p.customer_phone}</div>
                            </td>
                            <td>
                              <span
                                className={`rcm-badge ${
                                  p.segment === "vip"
                                    ? "rcm-badge-vip"
                                    : p.segment === "at_risk"
                                    ? "rcm-badge-danger"
                                    : "rcm-badge-muted"
                                }`}
                              >
                                {p.segment_display || p.segment}
                              </span>
                            </td>
                            <td>
                              <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginBottom: 4 }}>
                                {(p.tags || []).map((tg, idx) => (
                                  <span key={idx} className="rcm-badge rcm-badge-muted">
                                    {tg}
                                  </span>
                                ))}
                              </div>
                              {p.internal_notes && (
                                <div style={{ fontSize: 12, color: "#5b5466" }}>{p.internal_notes}</div>
                              )}
                            </td>
                            <td>
                              {p.orders_count ?? 0} {p.orders_count === 1 ? "order" : "orders"}
                              <div style={{ fontSize: 11.5, color: "#7c7587" }}>
                                {formatMoney(p.total_spend ?? p.total_spent ?? 0, user?.country)}
                              </div>
                              {p.last_order_at && (
                                <div style={{ fontSize: 11, color: "#9c94a6" }}>
                                  Last: {new Date(p.last_order_at).toLocaleDateString()}
                                </div>
                              )}
                            </td>
                            <td>
                              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                                <button
                                  type="button"
                                  className="rcm-btn rcm-btn-sm"
                                  onClick={() => toggleVipQuick(p)}
                                  title="Toggle VIP"
                                >
                                  <FiStar size={13} color={p.segment === "vip" ? "#c026d3" : "#7c7587"} />
                                  {p.segment === "vip" ? "VIP" : "Make VIP"}
                                </button>
                                <button
                                  type="button"
                                  className="rcm-btn rcm-btn-sm"
                                  onClick={() => openProfileModal(p)}
                                >
                                  <FiEdit3 size={13} /> Edit
                                </button>
                                <button
                                  type="button"
                                  className="rcm-btn rcm-btn-sm"
                                  onClick={() => openFollowUpModalFor(p)}
                                >
                                  <FiPlus size={13} /> Follow-Up
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="rcm-card">
              <div className="rcm-card-head">
                <h2 className="rcm-card-title">Follow-Up Queue</h2>
                <button type="button" className="rcm-btn rcm-btn-sm" onClick={() => setFuModalOpen(true)}>
                  <FiPlus size={13} /> Add
                </button>
              </div>

              {followups.length === 0 ? (
                <div style={{ fontSize: 13, color: "#898493", textAlign: "center", padding: 20 }}>
                  No follow-ups queued.
                </div>
              ) : (
                followups.map((fu) => (
                  <div key={fu.id} className="rcm-fu-item">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                      <strong>{fu.title}</strong>
                      <span
                        className={`rcm-badge ${
                          fu.status === "completed"
                            ? "rcm-badge-ok"
                            : fu.is_overdue
                            ? "rcm-badge-danger"
                            : "rcm-badge-warn"
                        }`}
                      >
                        {fu.status === "completed" ? "Done" : fu.is_overdue ? "Overdue" : "Pending"}
                      </span>
                    </div>
                    <div style={{ fontSize: 12.5, color: "#5b5466" }}>
                      {fu.customer_name || "Customer"} {fu.customer_phone ? `(${fu.customer_phone})` : ""}
                      {fu.assigned_to ? ` • Owner: ${fu.assigned_to}` : ""}
                    </div>
                    {fu.notes && <div style={{ fontSize: 12, color: "#7c7587" }}>{fu.notes}</div>}
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 2 }}>
                      <span style={{ fontSize: 11.5, color: "#898493" }}>
                        Due: {fu.due_at ? new Date(fu.due_at).toLocaleString() : "—"}
                      </span>
                      {fu.status === "pending" && (
                        <button
                          type="button"
                          className="rcm-btn rcm-btn-primary rcm-btn-sm"
                          onClick={() => markFollowUpDone(fu.id)}
                        >
                          <FiCheckCircle size={12} /> Mark Done
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </section>
          </div>
        </div>
      )}

      {editModal && (
        <div className="rcm-modal-backdrop" role="dialog" aria-modal="true">
          <form className="rcm-modal" onSubmit={saveProfile}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0 }}>{editModal.id ? "Edit CRM Profile" : "Add / Tag Customer"}</h3>
              <button type="button" className="rcm-btn rcm-btn-sm" onClick={() => setEditModal(null)}>
                <FiX size={14} />
              </button>
            </div>
            <div className="rcm-field">
              <label>Customer Phone *</label>
              <input
                required
                disabled={Boolean(editModal.id)}
                value={profileForm.customer_phone}
                onChange={(e) => setProfileForm({ ...profileForm, customer_phone: e.target.value })}
                placeholder="+14155550101"
              />
            </div>
            <div className="rcm-field">
              <label>Customer Name</label>
              <input
                value={profileForm.customer_name}
                onChange={(e) => setProfileForm({ ...profileForm, customer_name: e.target.value })}
              />
            </div>
            <div className="rcm-field">
              <label>Segment</label>
              <select
                value={profileForm.segment}
                onChange={(e) => setProfileForm({ ...profileForm, segment: e.target.value })}
              >
                <option value="regular">Regular</option>
                <option value="vip">VIP</option>
                <option value="wholesale">Wholesale</option>
                <option value="at_risk">At Risk</option>
              </select>
            </div>
            <div className="rcm-field">
              <label>Tags (comma separated)</label>
              <input
                value={profileForm.tags}
                onChange={(e) => setProfileForm({ ...profileForm, tags: e.target.value })}
                placeholder="priority, spicy-lover, corporate"
              />
            </div>
            <div className="rcm-field">
              <label>Internal Notes</label>
              <textarea
                rows={3}
                value={profileForm.internal_notes}
                onChange={(e) => setProfileForm({ ...profileForm, internal_notes: e.target.value })}
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="rcm-btn" onClick={() => setEditModal(null)}>Cancel</button>
              <button type="submit" className="rcm-btn rcm-btn-primary">Save Profile</button>
            </div>
          </form>
        </div>
      )}

      {fuModalOpen && (
        <div className="rcm-modal-backdrop" role="dialog" aria-modal="true">
          <form className="rcm-modal" onSubmit={submitFollowUp}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0 }}>New Customer Follow-Up</h3>
              <button type="button" className="rcm-btn rcm-btn-sm" onClick={() => setFuModalOpen(false)}>
                <FiX size={14} />
              </button>
            </div>
            <div className="rcm-field">
              <label>Title *</label>
              <input
                required
                value={fuForm.title}
                onChange={(e) => setFuForm({ ...fuForm, title: e.target.value })}
                placeholder="Call VIP about weekend catering quote"
              />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="rcm-field">
                <label>Customer Name</label>
                <input
                  value={fuForm.customer_name}
                  onChange={(e) => setFuForm({ ...fuForm, customer_name: e.target.value })}
                />
              </div>
              <div className="rcm-field">
                <label>Customer Phone</label>
                <input
                  value={fuForm.customer_phone}
                  onChange={(e) => setFuForm({ ...fuForm, customer_phone: e.target.value })}
                />
              </div>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="rcm-field">
                <label>Due Date / Time</label>
                <input
                  type="datetime-local"
                  value={fuForm.due_at}
                  onChange={(e) => setFuForm({ ...fuForm, due_at: e.target.value })}
                />
              </div>
              <div className="rcm-field">
                <label>Assigned Staff</label>
                <input
                  value={fuForm.assigned_to}
                  onChange={(e) => setFuForm({ ...fuForm, assigned_to: e.target.value })}
                  placeholder="Optional"
                />
              </div>
            </div>
            <div className="rcm-field">
              <label>Notes</label>
              <textarea
                rows={2}
                value={fuForm.notes}
                onChange={(e) => setFuForm({ ...fuForm, notes: e.target.value })}
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="rcm-btn" onClick={() => setFuModalOpen(false)}>Cancel</button>
              <button type="submit" className="rcm-btn rcm-btn-primary">Create Follow-Up</button>
            </div>
          </form>
        </div>
      )}

      {toast && <div className="rcm-toast">{toast}</div>}
    </OwnerLayout>
  );
}
