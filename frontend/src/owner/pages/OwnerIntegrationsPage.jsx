import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  FiBookOpen,
  FiCheckCircle,
  FiCopy,
  FiEye,
  FiEyeOff,
  FiLink2,
  FiLock,
  FiPause,
  FiPlay,
  FiPlus,
  FiRefreshCw,
  FiSend,
  FiTrash2,
  FiX,
} from "react-icons/fi";
import { SiGooglesheets } from "react-icons/si";
import OwnerLayout from "../components/OwnerLayout";
import { useAuth } from "../../context/AuthContext";
import { errorText } from "../../api/axiosClient";
import {
  createGoogleSheet,
  createWebhook,
  deleteGoogleSheet,
  deleteWebhook,
  getAppsScriptGuide,
  getLocalTestReceiverUrl,
  listGoogleSheets,
  listIntegrationLogs,
  listWebhooks,
  retryIntegrationLog,
  testGoogleSheet,
  testWebhook,
  updateGoogleSheet,
  updateWebhook,
} from "../../api/integrationsApi";
import "../../styles/integrations.css";

const DEPARTMENTS = [
  { value: "all", label: "All Departments" },
  { value: "restaurant", label: "Restaurant" },
  { value: "kitchen", label: "Kitchen" },
  { value: "pharmacy", label: "Pharmacy" },
  { value: "clinic", label: "Clinic" },
  { value: "hospital", label: "Hospital" },
  { value: "retail", label: "Retail" },
  { value: "grocery", label: "Grocery" },
  { value: "billing", label: "Billing" },
];

const EVENT_OPTIONS = [
  { value: "order.created", label: "New Order / Appointment" },
  { value: "order.updated", label: "Order / Status Update" },
  { value: "customer.upserted", label: "Customer / Patient Record" },
];

function formatDateTime(iso) {
  if (!iso) return "Never";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function maskSecret(secret) {
  if (!secret) return "••••••••";
  if (secret.length <= 12) return "••••••••••••";
  return `${secret.slice(0, 10)}••••••••••••${secret.slice(-4)}`;
}

function departmentLabel(val) {
  const found = DEPARTMENTS.find((d) => d.value === val);
  return found ? found.label : val || "All Departments";
}

export default function OwnerIntegrationsPage() {
  const { user } = useAuth();
  const isFeatureEnabled = Boolean(
    user?.is_superuser || user?.feature_flags?.integrations_sheets_webhooks
  );
  const [activeTab, setActiveTab] = useState("sheets");
  const [sheets, setSheets] = useState([]);
  const [webhooks, setWebhooks] = useState([]);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);

  // Filters for Sync History
  const [logTypeFilter, setLogTypeFilter] = useState("");
  const [logStatusFilter, setLogStatusFilter] = useState("");

  // Secret visibility map
  const [revealedSecrets, setRevealedSecrets] = useState({});

  // Modals
  const [guideOpen, setGuideOpen] = useState(false);
  const [guideData, setGuideData] = useState({ script: "", instructions: [] });
  const [guideLoading, setGuideLoading] = useState(false);

  const [sheetModalOpen, setSheetModalOpen] = useState(false);
  const [sheetForm, setSheetForm] = useState({
    name: "",
    webhook_url: "",
    orders_sheet_name: "LiveOrders",
    customers_sheet_name: "CustomerRecords",
    sync_orders: true,
    sync_customers: true,
  });

  const [webhookModalOpen, setWebhookModalOpen] = useState(false);
  const [webhookForm, setWebhookForm] = useState({
    name: "",
    department: "all",
    target_url: "",
    event_types: ["order.created", "order.updated", "customer.upserted"],
  });

  const [detailLog, setDetailLog] = useState(null);
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState(null);

  const showToast = useCallback((message, type = "success") => {
    setToast({ message, type });
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(null), 3600);
    return () => clearTimeout(timer);
  }, [toast]);

  const loadLogs = useCallback(async (typeVal = logTypeFilter, statusVal = logStatusFilter) => {
    const params = {};
    if (typeVal) params.integration_type = typeVal;
    if (statusVal) params.status = statusVal;
    const rows = await listIntegrationLogs(params);
    setLogs(rows);
  }, [logTypeFilter, logStatusFilter]);

  const loadAll = useCallback(async () => {
    if (!isFeatureEnabled) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [sh, wh, lg] = await Promise.all([
        listGoogleSheets(),
        listWebhooks(),
        listIntegrationLogs(),
      ]);
      setSheets(sh);
      setWebhooks(wh);
      setLogs(lg);
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setLoading(false);
    }
  }, [isFeatureEnabled, showToast]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleFilterChange = async (nextType, nextStatus) => {
    setLogTypeFilter(nextType);
    setLogStatusFilter(nextStatus);
    try {
      await loadLogs(nextType, nextStatus);
    } catch (err) {
      showToast(errorText(err), "error");
    }
  };

  const openGuideModal = async () => {
    setGuideOpen(true);
    if (guideData.script) return;
    setGuideLoading(true);
    try {
      const res = await getAppsScriptGuide();
      setGuideData({
        script: res.script || "",
        instructions: res.instructions || [],
      });
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setGuideLoading(false);
    }
  };

  const handleCopyText = async (txt, label) => {
    try {
      await navigator.clipboard.writeText(txt);
      showToast(`${label} copied to clipboard.`);
    } catch {
      showToast("Copy failed. Please select and copy manually.", "error");
    }
  };

  const handleCreateSheet = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const created = await createGoogleSheet(sheetForm);
      setSheets((prev) => [created, ...prev]);
      setSheetModalOpen(false);
      setSheetForm({
        name: "",
        webhook_url: "",
        orders_sheet_name: "LiveOrders",
        customers_sheet_name: "CustomerRecords",
        sync_orders: true,
        sync_customers: true,
      });
      setActiveTab("sheets");
      showToast(`Connected Google Sheet "${created.name}".`);
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleSheet = async (conn) => {
    setBusyId(`sheet-${conn.id}`);
    try {
      const updated = await updateGoogleSheet(conn.id, { is_active: !conn.is_active });
      setSheets((prev) => prev.map((item) => (item.id === conn.id ? updated : item)));
      showToast(updated.is_active ? `Resumed "${conn.name}".` : `Paused "${conn.name}".`);
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleTestSheet = async (conn) => {
    setBusyId(`sheet-test-${conn.id}`);
    try {
      const res = await testGoogleSheet(conn.id);
      if (res.connection) {
        setSheets((prev) => prev.map((item) => (item.id === conn.id ? res.connection : item)));
      }
      await loadLogs();
      if (res.log?.status === "success") {
        showToast(`Test row sent to "${conn.name}" (${res.log.duration_ms} ms).`);
      } else {
        showToast(res.log?.error_message || "Test row delivery failed.", "error");
      }
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleDeleteSheet = async (conn) => {
    if (!window.confirm(`Disconnect Google Sheet "${conn.name}"?`)) return;
    setBusyId(`sheet-del-${conn.id}`);
    try {
      await deleteGoogleSheet(conn.id);
      setSheets((prev) => prev.filter((item) => item.id !== conn.id));
      showToast(`Removed "${conn.name}".`);
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleWebhookEvent = (evtValue) => {
    setWebhookForm((prev) => {
      const exists = prev.event_types.includes(evtValue);
      const next = exists
        ? prev.event_types.filter((v) => v !== evtValue)
        : [...prev.event_types, evtValue];
      return { ...prev, event_types: next.length ? next : [evtValue] };
    });
  };

  const handleCreateWebhook = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const created = await createWebhook(webhookForm);
      setWebhooks((prev) => [created, ...prev]);
      setWebhookModalOpen(false);
      setWebhookForm({
        name: "",
        department: "all",
        target_url: "",
        event_types: ["order.created", "order.updated", "customer.upserted"],
      });
      setActiveTab("webhooks");
      showToast(`Added webhook "${created.name}".`);
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleWebhook = async (hook) => {
    setBusyId(`hook-${hook.id}`);
    try {
      const updated = await updateWebhook(hook.id, { is_active: !hook.is_active });
      setWebhooks((prev) => prev.map((item) => (item.id === hook.id ? updated : item)));
      showToast(updated.is_active ? `Resumed "${hook.name}".` : `Paused "${hook.name}".`);
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleTestWebhook = async (hook) => {
    setBusyId(`hook-test-${hook.id}`);
    try {
      const res = await testWebhook(hook.id);
      if (res.webhook) {
        setWebhooks((prev) => prev.map((item) => (item.id === hook.id ? res.webhook : item)));
      }
      await loadLogs();
      if (res.log?.status === "success") {
        showToast(`Signed test event sent to "${hook.name}" (${res.log.duration_ms} ms).`);
      } else {
        showToast(res.log?.error_message || "Test webhook delivery failed.", "error");
      }
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleDeleteWebhook = async (hook) => {
    if (!window.confirm(`Delete webhook "${hook.name}"?`)) return;
    setBusyId(`hook-del-${hook.id}`);
    try {
      await deleteWebhook(hook.id);
      setWebhooks((prev) => prev.filter((item) => item.id !== hook.id));
      showToast(`Deleted "${hook.name}".`);
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleRetryLog = async (log) => {
    setBusyId(`retry-${log.id}`);
    try {
      const res = await retryIntegrationLog(log.id);
      await loadLogs();
      if (res.log?.status === "success") {
        showToast(`Re-sent successfully (${res.log.duration_ms} ms).`);
      } else {
        showToast(res.log?.error_message || "Retry failed.", "error");
      }
    } catch (err) {
      showToast(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const primaryActionButton =
    activeTab === "webhooks" ? (
      <button type="button" className="ri-btn ri-btn-primary" onClick={() => setWebhookModalOpen(true)}>
        <FiPlus size={15} /> Add POS / Dept Webhook
      </button>
    ) : (
      <button type="button" className="ri-btn ri-btn-primary" onClick={() => setSheetModalOpen(true)}>
        <FiPlus size={15} /> Connect Google Sheet
      </button>
    );

  const headerActions = isFeatureEnabled ? (
    <div className="ri-header-actions">
      <button type="button" className="ri-btn" onClick={openGuideModal}>
        <FiBookOpen size={15} /> How to Connect Google Sheets (2-Min Guide)
      </button>
      {primaryActionButton}
    </div>
  ) : null;

  if (!isFeatureEnabled) {
    return (
      <OwnerLayout
        title="Google Sheets & External POS"
        subtitle="Automatically send live orders, appointments, and customer records to your Google Sheet or existing software."
      >
        <div className="ri-empty" style={{ borderStyle: "solid" }}>
          <div className="ri-empty-icon">
            <FiLock />
          </div>
          <h3>Google Sheets & POS Webhooks Not Enabled</h3>
          <p>
            Google Sheets Live Auto-Sync and Multi-Department External Software Webhooks are included on
            USA &amp; UK plans, or can be enabled for your workspace by Rides AI Support.
          </p>
          <div className="ri-header-actions">
            <Link to="/owner/settings?tab=billing" className="ri-btn ri-btn-primary" style={{ textDecoration: "none" }}>
              View Plan &amp; Billing Options
            </Link>
          </div>
        </div>
      </OwnerLayout>
    );
  }

  return (
    <OwnerLayout
      title="Google Sheets & External POS"
      subtitle="Automatically send live orders, appointments, and customer records to your Google Sheet or existing software."
      action={headerActions}
    >
      <div className="ri-page">
        <div className="ri-tabs-bar">
          <div className="ri-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "sheets"}
              className={`ri-tab ${activeTab === "sheets" ? "active" : ""}`}
              onClick={() => setActiveTab("sheets")}
            >
              <SiGooglesheets size={14} />
              <span>Google Sheets</span>
              <span className="ri-tab-count">{sheets.length}</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "webhooks"}
              className={`ri-tab ${activeTab === "webhooks" ? "active" : ""}`}
              onClick={() => setActiveTab("webhooks")}
            >
              <FiLink2 size={14} />
              <span>External Software (Webhooks)</span>
              <span className="ri-tab-count">{webhooks.length}</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "logs"}
              className={`ri-tab ${activeTab === "logs" ? "active" : ""}`}
              onClick={() => setActiveTab("logs")}
            >
              <FiRefreshCw size={14} />
              <span>Sync History</span>
              <span className="ri-tab-count">{logs.length}</span>
            </button>
          </div>
        </div>

        {/* Tab 1: Google Sheets */}
        {activeTab === "sheets" && (
          loading ? (
            <div className="ri-panel">Loading connected Google Sheets...</div>
          ) : sheets.length === 0 ? (
            <div className="ri-empty">
              <div className="ri-empty-icon">
                <SiGooglesheets />
              </div>
              <h3>No Google Sheet connected yet</h3>
              <p>
                Connect any Google Sheet in 2 minutes so every new order, appointment, and customer record
                updates automatically in real time.
              </p>
              <div className="ri-header-actions">
                <button type="button" className="ri-btn" onClick={openGuideModal}>
                  <FiBookOpen size={14} /> Open 2-Min Setup Guide
                </button>
                <button type="button" className="ri-btn ri-btn-primary" onClick={() => setSheetModalOpen(true)}>
                  <FiPlus size={14} /> Connect Google Sheet
                </button>
              </div>
            </div>
          ) : (
            <div className="ri-grid">
              {sheets.map((conn) => (
                <article key={conn.id} className={`ri-card ${conn.is_active ? "" : "paused"}`}>
                  <div className="ri-card-top">
                    <div className="ri-card-title">
                      <div className="ri-card-badge-icon">
                        <SiGooglesheets size={18} />
                      </div>
                      <div>
                        <h3>{conn.name}</h3>
                        <div className="ri-card-sub">{conn.webhook_url}</div>
                      </div>
                    </div>
                    <span className={`ri-pill ${conn.is_active ? "active" : "paused"}`}>
                      {conn.is_active ? "Active" : "Paused"}
                    </span>
                  </div>

                  <div className="ri-meta-box">
                    <div className="ri-meta-row">
                      <span className="ri-meta-label">Orders Tab</span>
                      <span className="ri-meta-value">
                        {conn.orders_sheet_name} {conn.sync_orders ? "(On)" : "(Off)"}
                      </span>
                    </div>
                    <div className="ri-meta-row">
                      <span className="ri-meta-label">Customers Tab</span>
                      <span className="ri-meta-value">
                        {conn.customers_sheet_name} {conn.sync_customers ? "(On)" : "(Off)"}
                      </span>
                    </div>
                    <div className="ri-meta-row">
                      <span className="ri-meta-label">Last Synced</span>
                      <span className="ri-meta-value">{formatDateTime(conn.last_synced_at)}</span>
                    </div>
                  </div>

                  {conn.last_error && <div className="ri-error-note">Last error: {conn.last_error}</div>}

                  <div className="ri-card-actions">
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm ri-btn-primary"
                      disabled={busyId === `sheet-test-${conn.id}`}
                      onClick={() => handleTestSheet(conn)}
                    >
                      <FiSend size={13} />
                      {busyId === `sheet-test-${conn.id}` ? "Sending..." : "Send Test Row"}
                    </button>
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm"
                      disabled={busyId === `sheet-${conn.id}`}
                      onClick={() => handleToggleSheet(conn)}
                    >
                      {conn.is_active ? <FiPause size={13} /> : <FiPlay size={13} />}
                      {conn.is_active ? "Pause" : "Resume"}
                    </button>
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm ri-btn-danger"
                      disabled={busyId === `sheet-del-${conn.id}`}
                      onClick={() => handleDeleteSheet(conn)}
                    >
                      <FiTrash2 size={13} /> Delete
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )
        )}

        {/* Tab 2: External Software (Webhooks) */}
        {activeTab === "webhooks" && (
          loading ? (
            <div className="ri-panel">Loading department webhooks...</div>
          ) : webhooks.length === 0 ? (
            <div className="ri-empty">
              <div className="ri-empty-icon">
                <FiLink2 />
              </div>
              <h3>No external software webhooks added yet</h3>
              <p>
                Route real-time signed JSON events to your existing POS, Kitchen Display, Pharmacy ERP, or
                hospital/clinic software by department.
              </p>
              <button type="button" className="ri-btn ri-btn-primary" onClick={() => setWebhookModalOpen(true)}>
                <FiPlus size={14} /> Add POS / Dept Webhook
              </button>
            </div>
          ) : (
            <div className="ri-grid">
              {webhooks.map((hook) => {
                const isRevealed = Boolean(revealedSecrets[hook.id]);
                return (
                  <article key={hook.id} className={`ri-card ${hook.is_active ? "" : "paused"}`}>
                    <div className="ri-card-top">
                      <div className="ri-card-title">
                        <div className="ri-card-badge-icon">
                          <FiLink2 size={18} />
                        </div>
                        <div>
                          <h3>{hook.name}</h3>
                          <div className="ri-card-sub">{hook.target_url}</div>
                        </div>
                      </div>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                        <span className="ri-pill dept">{departmentLabel(hook.department)}</span>
                        <span className={`ri-pill ${hook.is_active ? "active" : "paused"}`}>
                          {hook.is_active ? "Active" : "Paused"}
                        </span>
                      </div>
                    </div>

                    <div className="ri-meta-box">
                      <div className="ri-meta-row">
                        <span className="ri-meta-label">Signing Secret (HMAC-SHA256)</span>
                        <span className="ri-meta-value">Last triggered: {formatDateTime(hook.last_triggered_at)}</span>
                      </div>
                      <div className="ri-secret-row">
                        <code className="ri-secret-code">
                          {isRevealed ? hook.signing_secret : maskSecret(hook.signing_secret)}
                        </code>
                        <button
                          type="button"
                          className="ri-icon-btn"
                          title={isRevealed ? "Hide secret" : "Reveal secret"}
                          onClick={() =>
                            setRevealedSecrets((prev) => ({ ...prev, [hook.id]: !prev[hook.id] }))
                          }
                        >
                          {isRevealed ? <FiEyeOff size={14} /> : <FiEye size={14} />}
                        </button>
                        <button
                          type="button"
                          className="ri-icon-btn"
                          title="Copy signing secret"
                          onClick={() => handleCopyText(hook.signing_secret, "Signing secret")}
                        >
                          <FiCopy size={14} />
                        </button>
                      </div>
                    </div>

                    <div className="ri-chips">
                      {(hook.event_types || []).map((evt) => (
                        <span key={evt} className="ri-chip">
                          {evt}
                        </span>
                      ))}
                    </div>

                    <div className="ri-card-actions">
                      <button
                        type="button"
                        className="ri-btn ri-btn-sm ri-btn-primary"
                        disabled={busyId === `hook-test-${hook.id}`}
                        onClick={() => handleTestWebhook(hook)}
                      >
                        <FiSend size={13} />
                        {busyId === `hook-test-${hook.id}` ? "Sending..." : "Send Test Event"}
                      </button>
                      <button
                        type="button"
                        className="ri-btn ri-btn-sm"
                        disabled={busyId === `hook-${hook.id}`}
                        onClick={() => handleToggleWebhook(hook)}
                      >
                        {hook.is_active ? <FiPause size={13} /> : <FiPlay size={13} />}
                        {hook.is_active ? "Pause" : "Resume"}
                      </button>
                      <button
                        type="button"
                        className="ri-btn ri-btn-sm ri-btn-danger"
                        disabled={busyId === `hook-del-${hook.id}`}
                        onClick={() => handleDeleteWebhook(hook)}
                      >
                        <FiTrash2 size={13} /> Delete
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          )
        )}

        {/* Tab 3: Sync History */}
        {activeTab === "logs" && (
          <div className="ri-panel">
            <div className="ri-filter-bar">
              <div className="ri-filter-group">
                <select
                  className="ri-select ri-select-inline"
                  value={logTypeFilter}
                  onChange={(e) => handleFilterChange(e.target.value, logStatusFilter)}
                >
                  <option value="">All Destinations</option>
                  <option value="google_sheet">Google Sheets</option>
                  <option value="webhook">Webhooks</option>
                </select>

                <select
                  className="ri-select ri-select-inline"
                  value={logStatusFilter}
                  onChange={(e) => handleFilterChange(logTypeFilter, e.target.value)}
                >
                  <option value="">All Results</option>
                  <option value="success">Sent</option>
                  <option value="failed">Failed</option>
                </select>
              </div>

              <button type="button" className="ri-btn ri-btn-sm" onClick={() => loadLogs()}>
                <FiRefreshCw size={13} /> Refresh
              </button>
            </div>

            {logs.length === 0 ? (
              <div className="ri-empty" style={{ borderStyle: "solid" }}>
                <div className="ri-empty-icon">
                  <FiRefreshCw />
                </div>
                <h3>No sync history yet</h3>
                <p>
                  Delivery attempts appear here whenever an order, appointment, customer update, or manual test
                  is sent.
                </p>
              </div>
            ) : (
              <div className="ri-table-wrap">
                <table className="ri-table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Destination</th>
                      <th>Event</th>
                      <th>Status</th>
                      <th>Speed</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {logs.map((log) => (
                      <tr key={log.id}>
                        <td>{formatDateTime(log.created_at)}</td>
                        <td>
                          <strong>{log.target_name}</strong>
                          <div style={{ fontSize: 11.5, color: "#77717f" }}>
                            {log.integration_type === "google_sheet" ? "Google Sheet" : "Webhook"}
                            {log.department ? ` • ${log.department}` : ""}
                          </div>
                        </td>
                        <td>
                          <span className="ri-chip">{log.event_type}</span>
                        </td>
                        <td>
                          <span className={`ri-pill ${log.status}`}>
                            {log.status === "success" ? "Sent" : "Failed"}
                            {log.http_status ? ` (${log.http_status})` : ""}
                          </span>
                        </td>
                        <td>{log.duration_ms} ms</td>
                        <td>
                          <div style={{ display: "flex", gap: 6 }}>
                            <button
                              type="button"
                              className="ri-btn ri-btn-sm"
                              onClick={() => setDetailLog(log)}
                            >
                              Details
                            </button>
                            <button
                              type="button"
                              className="ri-btn ri-btn-sm ri-btn-primary"
                              disabled={busyId === `retry-${log.id}`}
                              onClick={() => handleRetryLog(log)}
                            >
                              <FiRefreshCw size={12} />
                              {busyId === `retry-${log.id}` ? "..." : "Retry"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Modal 1: 2-Min Google Sheets Guide */}
      {guideOpen && (
        <div className="ri-modal-backdrop" onClick={() => setGuideOpen(false)}>
          <div className="ri-modal ri-modal-wide" onClick={(e) => e.stopPropagation()}>
            <div className="ri-modal-head">
              <div>
                <h2>How to Connect Google Sheets (2-Min Guide)</h2>
                <p>No third-party paid tools needed — connect your Google Sheet directly using Apps Script.</p>
              </div>
              <button type="button" className="ri-icon-btn" onClick={() => setGuideOpen(false)}>
                <FiX size={16} />
              </button>
            </div>

            {guideLoading ? (
              <p>Loading setup steps...</p>
            ) : (
              <>
                <ol className="ri-guide-steps">
                  {guideData.instructions.map((step, idx) => (
                    <li key={idx}>{step}</li>
                  ))}
                </ol>

                <div className="ri-label-row" style={{ marginTop: 18 }}>
                  <span className="ri-label">Google Apps Script (Code.gs)</span>
                  <button
                    type="button"
                    className="ri-btn ri-btn-sm ri-btn-primary"
                    onClick={() => handleCopyText(guideData.script, "Apps Script")}
                  >
                    <FiCopy size={13} /> Copy Apps Script
                  </button>
                </div>
                <pre className="ri-code-pre">{guideData.script}</pre>
              </>
            )}

            <div className="ri-modal-foot" style={{ marginTop: 18 }}>
              <button type="button" className="ri-btn" onClick={() => setGuideOpen(false)}>
                Close
              </button>
              <button
                type="button"
                className="ri-btn ri-btn-primary"
                onClick={() => {
                  setGuideOpen(false);
                  setSheetModalOpen(true);
                }}
              >
                <FiPlus size={14} /> Connect Google Sheet Now
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal 2: Connect Google Sheet */}
      {sheetModalOpen && (
        <div className="ri-modal-backdrop" onClick={() => setSheetModalOpen(false)}>
          <div className="ri-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ri-modal-head">
              <div>
                <h2>Connect Google Sheet</h2>
                <p>Paste your Apps Script Web App URL to sync orders and customers live.</p>
              </div>
              <button type="button" className="ri-icon-btn" onClick={() => setSheetModalOpen(false)}>
                <FiX size={16} />
              </button>
            </div>

            <form className="ri-form" onSubmit={handleCreateSheet}>
              <div>
                <label className="ri-label">Connection Name</label>
                <input
                  className="ri-input"
                  required
                  placeholder="e.g. Main Operations Sheet"
                  value={sheetForm.name}
                  onChange={(e) => setSheetForm((p) => ({ ...p, name: e.target.value }))}
                />
              </div>

              <div>
                <label className="ri-label">Google Apps Script Web App URL</label>
                <input
                  className="ri-input"
                  type="url"
                  required
                  placeholder="https://script.google.com/macros/s/.../exec"
                  value={sheetForm.webhook_url}
                  onChange={(e) => setSheetForm((p) => ({ ...p, webhook_url: e.target.value }))}
                />
              </div>

              <div className="ri-field-row">
                <div>
                  <label className="ri-label">Orders Tab Name</label>
                  <input
                    className="ri-input"
                    value={sheetForm.orders_sheet_name}
                    onChange={(e) => setSheetForm((p) => ({ ...p, orders_sheet_name: e.target.value }))}
                  />
                </div>
                <div>
                  <label className="ri-label">Customers Tab Name</label>
                  <input
                    className="ri-input"
                    value={sheetForm.customers_sheet_name}
                    onChange={(e) => setSheetForm((p) => ({ ...p, customers_sheet_name: e.target.value }))}
                  />
                </div>
              </div>

              <div className="ri-check-list">
                <label className="ri-check">
                  <input
                    type="checkbox"
                    checked={sheetForm.sync_orders}
                    onChange={(e) => setSheetForm((p) => ({ ...p, sync_orders: e.target.checked }))}
                  />
                  <span>Sync Orders & Appointments</span>
                </label>
                <label className="ri-check">
                  <input
                    type="checkbox"
                    checked={sheetForm.sync_customers}
                    onChange={(e) => setSheetForm((p) => ({ ...p, sync_customers: e.target.checked }))}
                  />
                  <span>Sync Customer / Patient Records</span>
                </label>
              </div>

              <div className="ri-modal-foot">
                <button type="button" className="ri-btn" onClick={() => setSheetModalOpen(false)}>
                  Cancel
                </button>
                <button type="submit" className="ri-btn ri-btn-primary" disabled={saving}>
                  {saving ? "Saving..." : "Save Google Sheet"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal 3: Add POS / Department Webhook */}
      {webhookModalOpen && (
        <div className="ri-modal-backdrop" onClick={() => setWebhookModalOpen(false)}>
          <div className="ri-modal" onClick={(e) => e.stopPropagation()}>
            <div className="ri-modal-head">
              <div>
                <h2>Add External Software Webhook</h2>
                <p>Send HMAC-SHA256 signed events directly to your POS, KDS, or ERP endpoint.</p>
              </div>
              <button type="button" className="ri-icon-btn" onClick={() => setWebhookModalOpen(false)}>
                <FiX size={16} />
              </button>
            </div>

            <form className="ri-form" onSubmit={handleCreateWebhook}>
              <div className="ri-field-row">
                <div>
                  <label className="ri-label">Webhook Name</label>
                  <input
                    className="ri-input"
                    required
                    placeholder="e.g. Pharmacy POS Sync"
                    value={webhookForm.name}
                    onChange={(e) => setWebhookForm((p) => ({ ...p, name: e.target.value }))}
                  />
                </div>
                <div>
                  <label className="ri-label">Department</label>
                  <select
                    className="ri-select"
                    value={webhookForm.department}
                    onChange={(e) => setWebhookForm((p) => ({ ...p, department: e.target.value }))}
                  >
                    {DEPARTMENTS.map((d) => (
                      <option key={d.value} value={d.value}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <div className="ri-label-row">
                  <label className="ri-label">Destination URL</label>
                  <button
                    type="button"
                    className="ri-link-btn"
                    onClick={() =>
                      setWebhookForm((p) => ({ ...p, target_url: getLocalTestReceiverUrl() }))
                    }
                  >
                    Fill Local Test URL
                  </button>
                </div>
                <input
                  className="ri-input"
                  type="url"
                  required
                  placeholder="https://your-pos.example.com/webhooks/ridesai"
                  value={webhookForm.target_url}
                  onChange={(e) => setWebhookForm((p) => ({ ...p, target_url: e.target.value }))}
                />
              </div>

              <div>
                <label className="ri-label">Events to Send</label>
                <div className="ri-check-list">
                  {EVENT_OPTIONS.map((evt) => (
                    <label key={evt.value} className="ri-check">
                      <input
                        type="checkbox"
                        checked={webhookForm.event_types.includes(evt.value)}
                        onChange={() => handleToggleWebhookEvent(evt.value)}
                      />
                      <span>{evt.label}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div className="ri-modal-foot">
                <button type="button" className="ri-btn" onClick={() => setWebhookModalOpen(false)}>
                  Cancel
                </button>
                <button type="submit" className="ri-btn ri-btn-primary" disabled={saving}>
                  {saving ? "Saving..." : "Create Webhook"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal 4: Delivery Payload & Response Details */}
      {detailLog && (
        <div className="ri-modal-backdrop" onClick={() => setDetailLog(null)}>
          <div className="ri-modal ri-modal-wide" onClick={(e) => e.stopPropagation()}>
            <div className="ri-modal-head">
              <div>
                <h2>Sync Attempt Details</h2>
                <p>
                  {detailLog.target_name} • {detailLog.event_type} • {formatDateTime(detailLog.created_at)}
                </p>
              </div>
              <button type="button" className="ri-icon-btn" onClick={() => setDetailLog(null)}>
                <FiX size={16} />
              </button>
            </div>

            <div className="ri-meta-box">
              <div className="ri-meta-row">
                <span className="ri-meta-label">Destination URL</span>
                <span className="ri-meta-value" style={{ wordBreak: "break-all" }}>
                  {detailLog.target_url}
                </span>
              </div>
              <div className="ri-meta-row">
                <span className="ri-meta-label">Status & Speed</span>
                <span className="ri-meta-value">
                  {detailLog.status === "success" ? "Sent" : "Failed"}
                  {detailLog.http_status ? ` (HTTP ${detailLog.http_status})` : ""} • {detailLog.duration_ms} ms
                </span>
              </div>
            </div>

            {detailLog.error_message && (
              <div className="ri-error-note" style={{ marginTop: 12 }}>
                {detailLog.error_message}
              </div>
            )}

            <div style={{ marginTop: 14 }}>
              <span className="ri-label">Sent JSON Payload</span>
              <pre className="ri-code-pre">{JSON.stringify(detailLog.payload_json, null, 2)}</pre>
            </div>

            {detailLog.response_snippet && (
              <div style={{ marginTop: 14 }}>
                <span className="ri-label">Remote Response</span>
                <pre className="ri-code-pre">{detailLog.response_snippet}</pre>
              </div>
            )}

            <div className="ri-modal-foot" style={{ marginTop: 16 }}>
              <button type="button" className="ri-btn" onClick={() => setDetailLog(null)}>
                Close
              </button>
              <button
                type="button"
                className="ri-btn ri-btn-primary"
                onClick={() => {
                  const target = detailLog;
                  setDetailLog(null);
                  handleRetryLog(target);
                }}
              >
                <FiRefreshCw size={13} /> Retry Delivery
              </button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className={`ri-toast ${toast.type}`} role="status">
          <FiCheckCircle size={16} />
          <span>{toast.message}</span>
        </div>
      )}
    </OwnerLayout>
  );
}
