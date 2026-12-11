import { useCallback, useEffect, useState } from "react";
import {
  FiBookOpen,
  FiCheckCircle,
  FiCopy,
  FiEye,
  FiEyeOff,
  FiKey,
  FiLink2,
  FiPause,
  FiPlay,
  FiPlus,
  FiRefreshCw,
  FiSend,
  FiTrash2,
  FiX,
} from "react-icons/fi";
import { SiGooglesheets } from "react-icons/si";
import { errorText } from "../api/axiosClient";
import {
  createSuperAdminApiKey,
  getExternalApiBaseUrl,
  listSuperAdminApiKeys,
  revokeSuperAdminApiKey,
} from "../api/crmEmsApi";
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
} from "../api/integrationsApi";
import "../styles/integrations.css";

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

function fmtTime(iso) {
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

export default function AssistedIntegrationsModal({ company, onClose }) {
  const companyId = company?.id;
  const [tab, setTab] = useState("sheets");
  const [sheets, setSheets] = useState([]);
  const [webhooks, setWebhooks] = useState([]);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [revealed, setRevealed] = useState({});
  const [toast, setToast] = useState(null);

  const [showGuide, setShowGuide] = useState(false);
  const [guide, setGuide] = useState({ script: "", instructions: [] });

  const [showAddSheet, setShowAddSheet] = useState(false);
  const [sheetForm, setSheetForm] = useState({
    name: "Main Operations Sheet",
    webhook_url: "",
    orders_sheet_name: "LiveOrders",
    customers_sheet_name: "CustomerRecords",
    sync_orders: true,
    sync_customers: true,
  });

  const [showAddHook, setShowAddHook] = useState(false);
  const [hookForm, setHookForm] = useState({
    name: "",
    department: "all",
    target_url: "",
    event_types: ["order.created", "order.updated", "customer.upserted"],
  });

  const [apiKeys, setApiKeys] = useState([]);
  const [showAddKey, setShowAddKey] = useState(false);
  const [keyForm, setKeyForm] = useState({ name: "POS Partner Bridge", read: true, write: true });
  const [revealedRawKey, setRevealedRawKey] = useState("");

  const notify = useCallback((message, type = "success") => {
    setToast({ message, type });
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const loadAll = useCallback(async () => {
    if (!companyId) return;
    setLoading(true);
    try {
      const [sh, wh, lg, ak] = await Promise.all([
        listGoogleSheets(companyId),
        listWebhooks(companyId),
        listIntegrationLogs({}, companyId),
        listSuperAdminApiKeys(companyId),
      ]);
      setSheets(sh);
      setWebhooks(wh);
      setLogs(lg);
      setApiKeys(ak);
    } catch (e) {
      notify(errorText(e), "error");
    } finally {
      setLoading(false);
    }
  }, [companyId, notify]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const openGuide = async () => {
    setShowGuide((v) => !v);
    if (!guide.script) {
      try {
        const res = await getAppsScriptGuide();
        setGuide({ script: res.script || "", instructions: res.instructions || [] });
      } catch (e) {
        notify(errorText(e), "error");
      }
    }
  };

  const copyText = async (txt, label) => {
    try {
      await navigator.clipboard.writeText(txt);
      notify(`${label} copied.`);
    } catch {
      notify("Copy failed.", "error");
    }
  };

  const submitSheet = async (e) => {
    e.preventDefault();
    setBusyId("add-sheet");
    try {
      const created = await createGoogleSheet(sheetForm, companyId);
      setSheets((p) => [created, ...p]);
      setShowAddSheet(false);
      setSheetForm({
        name: "Main Operations Sheet",
        webhook_url: "",
        orders_sheet_name: "LiveOrders",
        customers_sheet_name: "CustomerRecords",
        sync_orders: true,
        sync_customers: true,
      });
      notify(`Connected Google Sheet for ${company.name}.`);
    } catch (err) {
      notify(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  const submitWebhook = async (e) => {
    e.preventDefault();
    setBusyId("add-hook");
    try {
      const created = await createWebhook(hookForm, companyId);
      setWebhooks((p) => [created, ...p]);
      setShowAddHook(false);
      setHookForm({
        name: "",
        department: "all",
        target_url: "",
        event_types: ["order.created", "order.updated", "customer.upserted"],
      });
      notify(`Added POS webhook for ${company.name}.`);
    } catch (err) {
      notify(errorText(err), "error");
    } finally {
      setBusyId(null);
    }
  };

  if (!company) return null;

  return (
    <div className="ri-modal-backdrop" onClick={onClose}>
      <div
        className="ri-modal"
        style={{ width: "min(920px, 100%)" }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="ri-modal-head">
          <div>
            <h2>Assisted Setup — {company.name}</h2>
            <p>
              Configure &amp; test Google Sheets Live Sync and Department Webhooks on behalf of{" "}
              <strong>{company.country_display || company.country || "United States"}</strong> client.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className="ri-btn ri-btn-sm" onClick={openGuide}>
              <FiBookOpen size={13} /> Apps Script Guide
            </button>
            <button type="button" className="ri-icon-btn" onClick={onClose}>
              <FiX size={16} />
            </button>
          </div>
        </div>

        {showGuide && (
          <div className="ri-panel" style={{ marginBottom: 14, background: "#faf7fb" }}>
            <div className="ri-label-row">
              <strong>2-Minute Google Apps Script Setup</strong>
              <button
                type="button"
                className="ri-btn ri-btn-sm ri-btn-primary"
                onClick={() => copyText(guide.script, "Apps Script")}
              >
                <FiCopy size={12} /> Copy Apps Script
              </button>
            </div>
            <ol className="ri-guide-steps">
              {guide.instructions.map((s, idx) => (
                <li key={idx}>{s}</li>
              ))}
            </ol>
          </div>
        )}

        <div className="ri-tabs-bar" style={{ marginBottom: 14 }}>
          <div className="ri-tabs">
            <button
              type="button"
              className={`ri-tab ${tab === "sheets" ? "active" : ""}`}
              onClick={() => setTab("sheets")}
            >
              <SiGooglesheets size={14} /> Google Sheets <span className="ri-tab-count">{sheets.length}</span>
            </button>
            <button
              type="button"
              className={`ri-tab ${tab === "webhooks" ? "active" : ""}`}
              onClick={() => setTab("webhooks")}
            >
              <FiLink2 size={14} /> Webhooks <span className="ri-tab-count">{webhooks.length}</span>
            </button>
            <button
              type="button"
              className={`ri-tab ${tab === "logs" ? "active" : ""}`}
              onClick={() => setTab("logs")}
            >
              <FiRefreshCw size={14} /> Logs <span className="ri-tab-count">{logs.length}</span>
            </button>
            <button
              type="button"
              className={`ri-tab ${tab === "apikeys" ? "active" : ""}`}
              onClick={() => setTab("apikeys")}
            >
              <FiKey size={14} /> Developer API Keys <span className="ri-tab-count">{apiKeys.length}</span>
            </button>
          </div>

          {tab === "sheets" && (
            <button
              type="button"
              className="ri-btn ri-btn-sm ri-btn-primary"
              onClick={() => setShowAddSheet((v) => !v)}
            >
              <FiPlus size={13} /> {showAddSheet ? "Cancel" : "Connect Sheet"}
            </button>
          )}
          {tab === "webhooks" && (
            <button
              type="button"
              className="ri-btn ri-btn-sm ri-btn-primary"
              onClick={() => setShowAddHook((v) => !v)}
            >
              <FiPlus size={13} /> {showAddHook ? "Cancel" : "Add Webhook"}
            </button>
          )}
          {tab === "apikeys" && (
            <button
              type="button"
              className="ri-btn ri-btn-sm ri-btn-primary"
              onClick={() => setShowAddKey((v) => !v)}
            >
              <FiPlus size={13} /> {showAddKey ? "Cancel" : "Generate Key"}
            </button>
          )}
        </div>

        {tab === "sheets" && showAddSheet && (
          <form className="ri-panel ri-form" style={{ marginBottom: 14 }} onSubmit={submitSheet}>
            <div className="ri-field-row">
              <div>
                <label className="ri-label">Connection Name</label>
                <input
                  className="ri-input"
                  required
                  value={sheetForm.name}
                  onChange={(e) => setSheetForm((p) => ({ ...p, name: e.target.value }))}
                />
              </div>
              <div>
                <label className="ri-label">Apps Script Web App URL</label>
                <input
                  className="ri-input"
                  type="url"
                  required
                  placeholder="https://script.google.com/macros/s/.../exec"
                  value={sheetForm.webhook_url}
                  onChange={(e) => setSheetForm((p) => ({ ...p, webhook_url: e.target.value }))}
                />
              </div>
            </div>
            <div className="ri-field-row">
              <div>
                <label className="ri-label">Orders Tab</label>
                <input
                  className="ri-input"
                  value={sheetForm.orders_sheet_name}
                  onChange={(e) => setSheetForm((p) => ({ ...p, orders_sheet_name: e.target.value }))}
                />
              </div>
              <div>
                <label className="ri-label">Customers Tab</label>
                <input
                  className="ri-input"
                  value={sheetForm.customers_sheet_name}
                  onChange={(e) => setSheetForm((p) => ({ ...p, customers_sheet_name: e.target.value }))}
                />
              </div>
            </div>
            <div className="ri-modal-foot">
              <button type="submit" className="ri-btn ri-btn-sm ri-btn-primary" disabled={busyId === "add-sheet"}>
                {busyId === "add-sheet" ? "Saving..." : "Save Sheet for Client"}
              </button>
            </div>
          </form>
        )}

        {tab === "webhooks" && showAddHook && (
          <form className="ri-panel ri-form" style={{ marginBottom: 14 }} onSubmit={submitWebhook}>
            <div className="ri-field-row">
              <div>
                <label className="ri-label">Webhook Name</label>
                <input
                  className="ri-input"
                  required
                  placeholder="e.g. Client ERP Sync"
                  value={hookForm.name}
                  onChange={(e) => setHookForm((p) => ({ ...p, name: e.target.value }))}
                />
              </div>
              <div>
                <label className="ri-label">Department</label>
                <select
                  className="ri-select"
                  value={hookForm.department}
                  onChange={(e) => setHookForm((p) => ({ ...p, department: e.target.value }))}
                >
                  {DEPARTMENTS.map((d) => (
                    <option key={d.value} value={d.value}>{d.label}</option>
                  ))}
                </select>
              </div>
            </div>
            <div>
              <div className="ri-label-row">
                <label className="ri-label">Target URL</label>
                <button
                  type="button"
                  className="ri-link-btn"
                  onClick={() => setHookForm((p) => ({ ...p, target_url: getLocalTestReceiverUrl() }))}
                >
                  Fill Local Test URL
                </button>
              </div>
              <input
                className="ri-input"
                type="url"
                required
                value={hookForm.target_url}
                onChange={(e) => setHookForm((p) => ({ ...p, target_url: e.target.value }))}
              />
            </div>
            <div className="ri-check-list">
              {EVENT_OPTIONS.map((evt) => (
                <label key={evt.value} className="ri-check">
                  <input
                    type="checkbox"
                    checked={hookForm.event_types.includes(evt.value)}
                    onChange={() =>
                      setHookForm((prev) => {
                        const has = prev.event_types.includes(evt.value);
                        const next = has
                          ? prev.event_types.filter((v) => v !== evt.value)
                          : [...prev.event_types, evt.value];
                        return { ...prev, event_types: next.length ? next : [evt.value] };
                      })
                    }
                  />
                  <span>{evt.label}</span>
                </label>
              ))}
            </div>
            <div className="ri-modal-foot">
              <button type="submit" className="ri-btn ri-btn-sm ri-btn-primary" disabled={busyId === "add-hook"}>
                {busyId === "add-hook" ? "Saving..." : "Save Webhook for Client"}
              </button>
            </div>
          </form>
        )}

        {loading ? (
          <div className="ri-panel">Loading client integrations...</div>
        ) : tab === "sheets" ? (
          sheets.length === 0 ? (
            <div className="ri-panel" style={{ textAlign: "center", color: "#77717f" }}>
              No Google Sheets configured for {company.name} yet.
            </div>
          ) : (
            <div className="ri-grid">
              {sheets.map((conn) => (
                <article key={conn.id} className={`ri-card ${conn.is_active ? "" : "paused"}`}>
                  <div className="ri-card-top">
                    <div className="ri-card-title">
                      <div className="ri-card-badge-icon"><SiGooglesheets size={17} /></div>
                      <div>
                        <h3>{conn.name}</h3>
                        <div className="ri-card-sub">{conn.webhook_url}</div>
                      </div>
                    </div>
                    <span className={`ri-pill ${conn.is_active ? "active" : "paused"}`}>
                      {conn.is_active ? "Active" : "Paused"}
                    </span>
                  </div>
                  <div style={{ fontSize: 12, color: "#77717f" }}>
                    Last synced: {fmtTime(conn.last_synced_at)}
                  </div>
                  {conn.last_error && <div className="ri-error-note">{conn.last_error}</div>}
                  <div className="ri-card-actions">
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm ri-btn-primary"
                      disabled={busyId === `st-${conn.id}`}
                      onClick={async () => {
                        setBusyId(`st-${conn.id}`);
                        try {
                          const res = await testGoogleSheet(conn.id, companyId);
                          await loadAll();
                          notify(
                            res.log?.status === "success"
                              ? `Test row sent (${res.log.duration_ms} ms).`
                              : res.log?.error_message || "Test failed.",
                            res.log?.status === "success" ? "success" : "error"
                          );
                        } catch (e) {
                          notify(errorText(e), "error");
                        } finally {
                          setBusyId(null);
                        }
                      }}
                    >
                      <FiSend size={12} /> Send Test Row
                    </button>
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm"
                      onClick={async () => {
                        try {
                          await updateGoogleSheet(conn.id, { is_active: !conn.is_active }, companyId);
                          await loadAll();
                        } catch (e) {
                          notify(errorText(e), "error");
                        }
                      }}
                    >
                      {conn.is_active ? <FiPause size={12} /> : <FiPlay size={12} />}
                      {conn.is_active ? "Pause" : "Resume"}
                    </button>
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm ri-btn-danger"
                      onClick={async () => {
                        if (!window.confirm(`Remove "${conn.name}"?`)) return;
                        try {
                          await deleteGoogleSheet(conn.id, companyId);
                          await loadAll();
                          notify("Sheet disconnected.");
                        } catch (e) {
                          notify(errorText(e), "error");
                        }
                      }}
                    >
                      <FiTrash2 size={12} /> Delete
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )
        ) : tab === "webhooks" ? (
          webhooks.length === 0 ? (
            <div className="ri-panel" style={{ textAlign: "center", color: "#77717f" }}>
              No POS / Department Webhooks configured for {company.name} yet.
            </div>
          ) : (
            <div className="ri-grid">
              {webhooks.map((hook) => (
                <article key={hook.id} className={`ri-card ${hook.is_active ? "" : "paused"}`}>
                  <div className="ri-card-top">
                    <div className="ri-card-title">
                      <div className="ri-card-badge-icon"><FiLink2 size={17} /></div>
                      <div>
                        <h3>{hook.name}</h3>
                        <div className="ri-card-sub">{hook.target_url}</div>
                      </div>
                    </div>
                    <span className="ri-pill dept">{hook.department}</span>
                  </div>
                  <div className="ri-secret-row">
                    <code className="ri-secret-code">
                      {revealed[hook.id] ? hook.signing_secret : maskSecret(hook.signing_secret)}
                    </code>
                    <button
                      type="button"
                      className="ri-icon-btn"
                      onClick={() => setRevealed((p) => ({ ...p, [hook.id]: !p[hook.id] }))}
                    >
                      {revealed[hook.id] ? <FiEyeOff size={13} /> : <FiEye size={13} />}
                    </button>
                    <button
                      type="button"
                      className="ri-icon-btn"
                      onClick={() => copyText(hook.signing_secret, "Signing secret")}
                    >
                      <FiCopy size={13} />
                    </button>
                  </div>
                  <div className="ri-card-actions">
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm ri-btn-primary"
                      disabled={busyId === `wt-${hook.id}`}
                      onClick={async () => {
                        setBusyId(`wt-${hook.id}`);
                        try {
                          const res = await testWebhook(hook.id, companyId);
                          await loadAll();
                          notify(
                            res.log?.status === "success"
                              ? `Test event sent (${res.log.duration_ms} ms).`
                              : res.log?.error_message || "Test failed.",
                            res.log?.status === "success" ? "success" : "error"
                          );
                        } catch (e) {
                          notify(errorText(e), "error");
                        } finally {
                          setBusyId(null);
                        }
                      }}
                    >
                      <FiSend size={12} /> Send Test Event
                    </button>
                    <button
                      type="button"
                      className="ri-btn ri-btn-sm ri-btn-danger"
                      onClick={async () => {
                        if (!window.confirm(`Delete "${hook.name}"?`)) return;
                        try {
                          await deleteWebhook(hook.id, companyId);
                          await loadAll();
                          notify("Webhook deleted.");
                        } catch (e) {
                          notify(errorText(e), "error");
                        }
                      }}
                    >
                      <FiTrash2 size={12} /> Delete
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )
        ) : tab === "apikeys" ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {revealedRawKey && (
              <div
                style={{
                  background: "#ecfdf3",
                  border: "1px solid #abefc6",
                  borderRadius: 12,
                  padding: "12px 14px",
                  fontSize: 13,
                  color: "#067647",
                  display: "flex",
                  flexDirection: "column",
                  gap: 8,
                }}
              >
                <strong>One-Time Developer API Key (Copy now — shown only once):</strong>
                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <code style={{ background: "#fff", padding: "4px 8px", borderRadius: 6, border: "1px solid #d1fae5" }}>
                    {revealedRawKey}
                  </code>
                  <button
                    type="button"
                    className="ri-btn ri-btn-sm"
                    onClick={() => copyText(revealedRawKey, "API Key")}
                  >
                    <FiCopy size={12} /> Copy Key
                  </button>
                  <button
                    type="button"
                    className="ri-btn ri-btn-sm"
                    onClick={() =>
                      copyText(
                        `curl -H "X-API-Key: ${revealedRawKey}" ${getExternalApiBaseUrl()}/me/`,
                        "cURL Snippet"
                      )
                    }
                  >
                    <FiCopy size={12} /> Copy cURL
                  </button>
                </div>
              </div>
            )}

            {showAddKey && (
              <form
                className="ri-panel ri-form"
                onSubmit={async (e) => {
                  e.preventDefault();
                  const scopes = [];
                  if (keyForm.read) scopes.push("read");
                  if (keyForm.write) scopes.push("write");
                  if (!scopes.length) {
                    notify("Select at least one scope.", "error");
                    return;
                  }
                  try {
                    const created = await createSuperAdminApiKey(companyId, {
                      name: keyForm.name,
                      scopes,
                    });
                    setRevealedRawKey(created.raw_key || "");
                    setShowAddKey(false);
                    setKeyForm({ name: "POS Partner Bridge", read: true, write: true });
                    await loadAll();
                    notify("Developer API Key generated.");
                  } catch (err) {
                    notify(errorText(err), "error");
                  }
                }}
              >
                <div className="ri-field-row">
                  <div>
                    <label>Key Label</label>
                    <input
                      required
                      value={keyForm.name}
                      onChange={(e) => setKeyForm({ ...keyForm, name: e.target.value })}
                      placeholder="UK POS Bridge"
                    />
                  </div>
                  <div style={{ display: "flex", alignItems: "flex-end", gap: 14, paddingBottom: 8 }}>
                    <label style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                      <input
                        type="checkbox"
                        checked={keyForm.read}
                        onChange={(e) => setKeyForm({ ...keyForm, read: e.target.checked })}
                      />
                      <span>read</span>
                    </label>
                    <label style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                      <input
                        type="checkbox"
                        checked={keyForm.write}
                        onChange={(e) => setKeyForm({ ...keyForm, write: e.target.checked })}
                      />
                      <span>write</span>
                    </label>
                  </div>
                </div>
                <div style={{ display: "flex", justifyContent: "flex-end" }}>
                  <button type="submit" className="ri-btn ri-btn-sm ri-btn-primary">
                    Generate Key
                  </button>
                </div>
              </form>
            )}

            <div className="ri-table-wrap">
              <table className="ri-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Prefix</th>
                    <th>Scopes</th>
                    <th>Status</th>
                    <th>Last Used</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {apiKeys.length === 0 ? (
                    <tr>
                      <td colSpan={6} style={{ textAlign: "center", color: "#77717f" }}>
                        No Developer API Keys issued for this company.
                      </td>
                    </tr>
                  ) : (
                    apiKeys.map((k) => (
                      <tr key={k.id}>
                        <td><strong>{k.name}</strong></td>
                        <td><code>{k.key_prefix}...</code></td>
                        <td>{(k.scopes || []).join(", ")}</td>
                        <td>
                          <span className={`ri-pill ${k.is_active ? "success" : "failed"}`}>
                            {k.is_active ? "Active" : "Revoked"}
                          </span>
                        </td>
                        <td>{fmtTime(k.last_used_at)}</td>
                        <td>
                          {k.is_active ? (
                            <button
                              type="button"
                              className="ri-btn ri-btn-sm ri-btn-danger"
                              onClick={async () => {
                                try {
                                  await revokeSuperAdminApiKey(k.id);
                                  await loadAll();
                                  notify("API Key revoked.");
                                } catch (err) {
                                  notify(errorText(err), "error");
                                }
                              }}
                            >
                              Revoke
                            </button>
                          ) : (
                            <span style={{ fontSize: 12, color: "#898493" }}>Revoked</span>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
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
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {logs.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: "center", color: "#77717f" }}>No logs recorded yet.</td>
                  </tr>
                ) : (
                  logs.map((lg) => (
                    <tr key={lg.id}>
                      <td>{fmtTime(lg.created_at)}</td>
                      <td>{lg.target_name}</td>
                      <td><span className="ri-chip">{lg.event_type}</span></td>
                      <td><span className={`ri-pill ${lg.status}`}>{lg.status}</span></td>
                      <td>{lg.duration_ms} ms</td>
                      <td>
                        <button
                          type="button"
                          className="ri-btn ri-btn-sm ri-btn-primary"
                          onClick={async () => {
                            try {
                              const res = await retryIntegrationLog(lg.id, companyId);
                              await loadAll();
                              notify(
                                res.log?.status === "success" ? "Retry succeeded." : "Retry failed.",
                                res.log?.status === "success" ? "success" : "error"
                              );
                            } catch (e) {
                              notify(errorText(e), "error");
                            }
                          }}
                        >
                          Retry
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {toast && (
          <div className={`ri-toast ${toast.type}`} role="status">
            <FiCheckCircle size={15} />
            <span>{toast.message}</span>
          </div>
        )}
      </div>
    </div>
  );
}
