import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FiCheckSquare, FiClock, FiLock, FiLogIn, FiLogOut, FiPlus, FiX } from "react-icons/fi";
import OwnerLayout from "../components/OwnerLayout";
import { useAuth } from "../../context/AuthContext";
import { errorText } from "../../api/axiosClient";
import {
  checkInEMSShift,
  checkOutEMSShift,
  createEMSShift,
  getEMSAnalytics,
  listEMSShifts,
} from "../../api/crmEmsApi";
import "../../styles/crmEms.css";

export default function OwnerEMSPage() {
  const { user } = useAuth();
  const flagEnabled = Boolean(user?.is_superuser || user?.feature_flags?.ems_addon);
  const toggleEnabled = Boolean(user?.is_superuser || (user?.module_toggles?.ems_enabled ?? true));
  const isEnabled = flagEnabled && toggleEnabled;

  const [analytics, setAnalytics] = useState({
    avg_ready_minutes: 0,
    avg_collection_minutes: 0,
    completed_orders_count: 0,
    completed_dispatches_today: 0,
    active_shifts_count: 0,
    completed_shifts_count: 0,
    total_shifts_count: 0,
    shift_completion_rate_pct: 0,
    department_breakdown: [],
  });
  const [shifts, setShifts] = useState([]);
  const [deptFilter, setDeptFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [shiftForm, setShiftForm] = useState({
    staff_name: "",
    department: "kitchen",
    role_label: "",
    shift_date: new Date().toISOString().slice(0, 10),
    start_time: "09:00",
    end_time: "17:00",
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
      const [ana, sh] = await Promise.all([
        getEMSAnalytics(),
        listEMSShifts({ department: deptFilter === "all" ? undefined : deptFilter }),
      ]);
      setAnalytics(ana || {});
      setShifts(sh);
    } catch (err) {
      showToast(errorText(err, "Could not load EMS & shift data."));
    } finally {
      setLoading(false);
    }
  }, [isEnabled, deptFilter, showToast]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCheckIn = async (s) => {
    try {
      await checkInEMSShift(s.id);
      showToast(`${s.staff_name} checked in.`);
      await loadAll();
    } catch (err) {
      showToast(errorText(err, "Could not check in."));
    }
  };

  const handleCheckOut = async (s) => {
    try {
      await checkOutEMSShift(s.id);
      showToast(`${s.staff_name} checked out.`);
      await loadAll();
    } catch (err) {
      showToast(errorText(err, "Could not check out."));
    }
  };

  const handleCreateShift = async (e) => {
    e.preventDefault();
    try {
      await createEMSShift(shiftForm);
      showToast("Staff shift scheduled.");
      setModalOpen(false);
      setShiftForm({
        staff_name: "",
        department: "kitchen",
        role_label: "",
        shift_date: new Date().toISOString().slice(0, 10),
        start_time: "09:00",
        end_time: "17:00",
        notes: "",
      });
      await loadAll();
    } catch (err) {
      showToast(errorText(err, "Could not add shift."));
    }
  };

  return (
    <OwnerLayout
      title="EMS, Staff Shifts & Turnaround"
      subtitle="Track live employee shifts, check-ins, and real cross-department turnaround speed."
      action={
        isEnabled ? (
          <button type="button" className="rcm-btn rcm-btn-primary" onClick={() => setModalOpen(true)}>
            <FiPlus size={15} /> Add Shift
          </button>
        ) : null
      }
    >
      {!isEnabled ? (
        <div className="rcm-gate">
          <FiLock size={34} color="#a94acb" />
          <h2 style={{ margin: 0, fontFamily: "Space Grotesk, sans-serif" }}>
            {!flagEnabled ? "EMS Add-On Not Available in Your Region" : "EMS & Shifts Module Is Turned Off"}
          </h2>
          <p style={{ margin: 0, color: "#6b6377", lineHeight: 1.6 }}>
            {!flagEnabled
              ? "Staff Shifts & Performance Analytics are enabled by default for UK and USA accounts, or when unlocked by SuperAdmin."
              : "You turned off the EMS & Shifts module in Settings. Re-enable it anytime in Modular Add-Ons."}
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
              <span className="rcm-kpi-label">Active Shifts</span>
              <span className="rcm-kpi-val" style={{ color: "#15803d" }}>{analytics.active_shifts_count ?? 0}</span>
              <span className="rcm-kpi-sub">Completion rate: {analytics.shift_completion_rate_pct ?? 0}%</span>
            </div>
            <div className="rcm-kpi">
              <span className="rcm-kpi-label">Avg Dispatch Ready Time</span>
              <span className="rcm-kpi-val">{analytics.avg_ready_minutes ?? 0}m</span>
              <span className="rcm-kpi-sub">Created -&gt; Ready for Pickup</span>
            </div>
            <div className="rcm-kpi">
              <span className="rcm-kpi-label">Avg Collection Time</span>
              <span className="rcm-kpi-val" style={{ color: "#a94acb" }}>{analytics.avg_collection_minutes ?? 0}m</span>
              <span className="rcm-kpi-sub">Created -&gt; Collected</span>
            </div>
            <div className="rcm-kpi">
              <span className="rcm-kpi-label">Completed Today</span>
              <span className="rcm-kpi-val">{analytics.completed_dispatches_today ?? 0}</span>
              <span className="rcm-kpi-sub">Delivered orders: {analytics.completed_orders_count ?? 0}</span>
            </div>
          </div>

          <section className="rcm-card">
            <div className="rcm-card-head">
              <h2 className="rcm-card-title">Department Turnaround Breakdown</h2>
            </div>
            {(analytics.department_breakdown || []).length === 0 ? (
              <div style={{ fontSize: 13, color: "#898493" }}>No dispatch turnaround samples recorded yet.</div>
            ) : (
              <div className="rcm-dept-grid">
                {analytics.department_breakdown.map((d) => (
                  <div key={d.department} className="rcm-dept-box">
                    <strong style={{ textTransform: "capitalize" }}>{d.department}</strong>
                    <div style={{ fontSize: 12.5, color: "#5b5466" }}>
                      Ready Avg: <strong>{d.avg_ready_minutes}m</strong> • Collect Avg:{" "}
                      <strong>{d.avg_collection_minutes}m</strong>
                    </div>
                    <div style={{ fontSize: 12, color: "#7c7587" }}>
                      Active: {d.active_tickets} • Collected: {d.collected_tickets}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="rcm-card">
            <div className="rcm-card-head">
              <h2 className="rcm-card-title">Staff Shifts Roster</h2>
              <div className="rcm-pills">
                {["all", "kitchen", "pharmacy", "counter", "reception", "delivery"].map((dep) => (
                  <button
                    key={dep}
                    type="button"
                    className={`rcm-pill ${deptFilter === dep ? "is-active" : ""}`}
                    onClick={() => setDeptFilter(dep)}
                  >
                    {dep === "all" ? "All Depts" : dep}
                  </button>
                ))}
              </div>
            </div>

            {loading ? (
              <div>Loading staff shifts...</div>
            ) : (
              <div className="rcm-table-wrap">
                <table className="rcm-table">
                  <thead>
                    <tr>
                      <th>Staff Member</th>
                      <th>Department</th>
                      <th>Date &amp; Window</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shifts.length === 0 ? (
                      <tr>
                        <td colSpan={5} style={{ textAlign: "center", color: "#898493", padding: 24 }}>
                          No shifts scheduled. Click "+ Add Shift" to create one.
                        </td>
                      </tr>
                    ) : (
                      shifts.map((s) => (
                        <tr key={s.id}>
                          <td>
                            <strong>{s.staff_name}</strong>
                            {s.role_label && <div style={{ fontSize: 12, color: "#7c7587" }}>{s.role_label}</div>}
                          </td>
                          <td style={{ textTransform: "capitalize" }}>{s.department}</td>
                          <td>
                            <div>{s.shift_date}</div>
                            <div style={{ fontSize: 12, color: "#7c7587" }}>
                              <FiClock size={11} /> {s.start_time} – {s.end_time}
                            </div>
                          </td>
                          <td>
                            <span
                              className={`rcm-badge ${
                                s.status === "active"
                                  ? "rcm-badge-ok"
                                  : s.status === "completed"
                                  ? "rcm-badge-vip"
                                  : s.status === "missed"
                                  ? "rcm-badge-danger"
                                  : "rcm-badge-muted"
                              }`}
                            >
                              {s.status}
                            </span>
                          </td>
                          <td>
                            <div style={{ display: "flex", gap: 6 }}>
                              {s.status === "scheduled" && (
                                <button
                                  type="button"
                                  className="rcm-btn rcm-btn-primary rcm-btn-sm"
                                  onClick={() => handleCheckIn(s)}
                                >
                                  <FiLogIn size={12} /> Check In
                                </button>
                              )}
                              {s.status === "active" && (
                                <button
                                  type="button"
                                  className="rcm-btn rcm-btn-sm"
                                  onClick={() => handleCheckOut(s)}
                                >
                                  <FiLogOut size={12} /> Check Out
                                </button>
                              )}
                              {s.status === "completed" && (
                                <span style={{ fontSize: 12, color: "#15803d", display: "inline-flex", alignItems: "center", gap: 4 }}>
                                  <FiCheckSquare size={12} /> Shift Done
                                </span>
                              )}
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
        </div>
      )}

      {modalOpen && (
        <div className="rcm-modal-backdrop" role="dialog" aria-modal="true">
          <form className="rcm-modal" onSubmit={handleCreateShift}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h3 style={{ margin: 0 }}>Schedule Staff Shift</h3>
              <button type="button" className="rcm-btn rcm-btn-sm" onClick={() => setModalOpen(false)}>
                <FiX size={14} />
              </button>
            </div>
            <div className="rcm-field">
              <label>Staff Name *</label>
              <input
                required
                value={shiftForm.staff_name}
                onChange={(e) => setShiftForm({ ...shiftForm, staff_name: e.target.value })}
                placeholder="e.g. Ayesha Tariq"
              />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="rcm-field">
                <label>Department</label>
                <select
                  value={shiftForm.department}
                  onChange={(e) => setShiftForm({ ...shiftForm, department: e.target.value })}
                >
                  <option value="kitchen">Kitchen</option>
                  <option value="pharmacy">Pharmacy</option>
                  <option value="counter">Counter</option>
                  <option value="reception">Reception</option>
                  <option value="delivery">Delivery</option>
                  <option value="lab">Lab</option>
                </select>
              </div>
              <div className="rcm-field">
                <label>Role Label</label>
                <input
                  value={shiftForm.role_label}
                  onChange={(e) => setShiftForm({ ...shiftForm, role_label: e.target.value })}
                  placeholder="Shift Lead"
                />
              </div>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
              <div className="rcm-field">
                <label>Date</label>
                <input
                  type="date"
                  value={shiftForm.shift_date}
                  onChange={(e) => setShiftForm({ ...shiftForm, shift_date: e.target.value })}
                />
              </div>
              <div className="rcm-field">
                <label>Start</label>
                <input
                  type="time"
                  value={shiftForm.start_time}
                  onChange={(e) => setShiftForm({ ...shiftForm, start_time: e.target.value })}
                />
              </div>
              <div className="rcm-field">
                <label>End</label>
                <input
                  type="time"
                  value={shiftForm.end_time}
                  onChange={(e) => setShiftForm({ ...shiftForm, end_time: e.target.value })}
                />
              </div>
            </div>
            <div className="rcm-field">
              <label>Notes</label>
              <input
                value={shiftForm.notes}
                onChange={(e) => setShiftForm({ ...shiftForm, notes: e.target.value })}
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="rcm-btn" onClick={() => setModalOpen(false)}>Cancel</button>
              <button type="submit" className="rcm-btn rcm-btn-primary">Save Shift</button>
            </div>
          </form>
        </div>
      )}

      {toast && <div className="rcm-toast">{toast}</div>}
    </OwnerLayout>
  );
}
