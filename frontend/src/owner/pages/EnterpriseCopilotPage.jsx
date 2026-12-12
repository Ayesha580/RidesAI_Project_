import { useCallback, useEffect, useRef, useState } from "react";
import {
  FiActivity,
  FiBookOpen,
  FiCheckCircle,
  FiCpu,
  FiFileText,
  FiFolder,
  FiLock,
  FiMessageSquare,
  FiMic,
  FiMicOff,
  FiPlus,
  FiSend,
  FiShield,
  FiTrash2,
  FiUpload,
  FiXCircle,
  FiZap,
} from "react-icons/fi";
import OwnerLayout from "../components/OwnerLayout";
import { useAuth } from "../../context/AuthContext";
import { errorText } from "../../api/axiosClient";
import { enterpriseCopilotApi } from "../../api/enterpriseCopilotApi";

const CATEGORIES = [
  { value: "sop", label: "SOP / Operations Manual" },
  { value: "contract", label: "Contract / SLA" },
  { value: "financial", label: "Financial / Pricing Sheet" },
  { value: "catalog", label: "Catalog / Inventory Spec" },
  { value: "policy", label: "Company Policy / Compliance" },
  { value: "other", label: "Other Document" },
];

const AUTO_EXECUTE_STORAGE_KEY = "ridesai_enterprise_copilot_auto_execute";
const SpeechRecognitionAPI =
  typeof window !== "undefined"
    ? window.SpeechRecognition || window.webkitSpeechRecognition || null
    : null;

const QUICK_PROMPTS = [
  "Summarize key obligations and SLAs across our uploaded documents alongside live 30-day metrics.",
  "Check inventory alerts and customer follow-ups, and propose immediate operational actions.",
  "Extract key customer-facing policies from our vault that should be added to the AI Knowledge Base.",
];

const css = `
.ec-tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:20px;border-bottom:1px solid var(--ol-border,#f0eaf2);padding-bottom:10px}
.ec-tab{
  display:inline-flex;align-items:center;gap:8px;padding:9px 16px;border-radius:10px;
  border:1px solid var(--ol-border,#f0e8f1);background:#fff;color:#4a4358;
  font-size:13.5px;font-weight:650;cursor:pointer;transition:all .15s ease;
}
.ec-tab:hover{background:#faf7fb;border-color:#e9d5ff}
.ec-tab.on{background:#fdf4ff;color:#86198f;border-color:#f0abfc;box-shadow:0 2px 8px rgba(255,119,255,.15)}

.ec-kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px;margin-bottom:18px}
.ec-kpi{background:#fff;border:1px solid #f0e8f1;border-radius:14px;padding:14px 16px}
.ec-kpi-lbl{font-size:11.5px;font-weight:700;color:#898493;text-transform:uppercase;letter-spacing:.05em}
.ec-kpi-val{font-size:22px;font-weight:800;color:#292331;margin-top:4px}
.ec-kpi-sub{font-size:12px;color:#6b6478;margin-top:2px}

.ec-chat-grid{display:grid;grid-template-columns:260px minmax(0,1fr);gap:16px;align-items:start}
.ec-panel{background:#fff;border:1px solid #f0e8f1;border-radius:16px;padding:18px}
.ec-ses-item{
  width:100%;text-align:left;padding:10px 12px;border-radius:10px;border:1px solid transparent;
  background:#faf7fb;color:#292331;font-size:13px;font-weight:600;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px;
}
.ec-ses-item:hover{border-color:#f0abfc;background:#fdf4ff}
.ec-ses-item.on{background:#fdf4ff;border-color:#d946ef;color:#86198f}

.ec-msg{padding:14px 16px;border-radius:14px;border:1px solid #f0e8f1;margin-bottom:12px}
.ec-msg.user{background:#fdf4ff;border-color:#f5d0fe;margin-left:32px}
.ec-msg.assistant{background:#fff;border-color:#ede9fe;margin-right:12px}

.ec-cite{
  display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;
  background:#f8fafc;border:1px solid #e2e8f0;font-size:11.5px;font-weight:650;color:#334155;
}
.ec-action-card{
  margin-top:10px;padding:12px 14px;border-radius:12px;border:1px solid #f0abfc;background:#fffaff;
  display:flex;flex-direction:column;gap:8px;
}
.ec-badge{
  display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;
  font-size:11px;font-weight:750;text-transform:uppercase;letter-spacing:.03em;
}
.ec-badge.ready,.ec-badge.executed,.ec-badge.low{background:#ecfdf5;color:#047857;border:1px solid #a7f3d0}
.ec-badge.proposed,.ec-badge.medium{background:#fffbeb;color:#b45309;border:1px solid #fde68a}
.ec-badge.failed,.ec-badge.rejected,.ec-badge.high{background:#fef2f2;color:#b91c1c;border:1px solid #fecaca}
.ec-badge.cat{background:#f5f3ff;color:#6d28d9;border:1px solid #ddd6fe}

.ec-btn{
  display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:10px;font-size:13px;font-weight:700;cursor:pointer;border:1px solid #e2e8f0;background:#fff;color:#292331;
}
.ec-btn:disabled{opacity:.55;cursor:not-allowed}
.ec-btn-primary{background:#ff77ff;border-color:#ff77ff;color:#fff;box-shadow:0 3px 10px rgba(255,119,255,.2)}
.ec-btn-approve{background:#059669;border-color:#059669;color:#fff}
.ec-btn-reject{background:#fff;border-color:#fecaca;color:#b91c1c}
.ec-input{
  width:100%;padding:10px 12px;border:1px solid #e5dce8;border-radius:10px;font-size:13.5px;background:#fff;color:#292331;box-sizing:border-box;
}
.ec-input:focus{outline:none;border-color:#ff77ff;box-shadow:0 0 0 3px rgba(255,119,255,.18)}
.ec-mode-wrap{
  display:inline-flex;align-items:center;gap:4px;padding:3px;border-radius:999px;
  background:#fff;border:1px solid #f0abfc;
}
.ec-mode-btn{
  border:0;border-radius:999px;padding:5px 11px;font-size:12px;font-weight:700;cursor:pointer;
  background:transparent;color:#6b6478;transition:all .15s ease;
}
.ec-mode-btn.on{background:#fdf4ff;color:#86198f;box-shadow:0 1px 4px rgba(169,74,203,.15)}
.ec-mode-btn.auto.on{background:#ecfdf5;color:#047857}
.ec-mic-btn{
  display:inline-flex;align-items:center;justify-content:center;width:42px;height:42px;flex-shrink:0;
  border-radius:10px;border:1px solid #f0abfc;background:#fdf4ff;color:#86198f;cursor:pointer;
}
.ec-mic-btn.listening{
  background:#fef2f2;border-color:#ef4444;color:#b91c1c;
  box-shadow:0 0 0 3px rgba(239,68,68,.2);
}

@media(max-width:960px){
  .ec-chat-grid{grid-template-columns:1fr}
  .ec-msg.user{margin-left:0}
}
`;

function formatBytes(bytes) {
  const b = Number(bytes || 0);
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
  return `${(b / (1024 * 1024)).toFixed(2)} MB`;
}

export default function EnterpriseCopilotPage() {
  const { user } = useAuth();
  const hasAccess = Boolean(user?.feature_flags?.enterprise_copilot);

  const [tab, setTab] = useState("research"); // "research" | "vault" | "insights"
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [snapshot, setSnapshot] = useState(null);

  // Vault state
  const [documents, setDocuments] = useState([]);
  const [docsLoading, setDocsLoading] = useState(false);
  const [docCategoryFilter, setDocCategoryFilter] = useState("all");
  const [docSearch, setDocSearch] = useState("");
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadCategory, setUploadCategory] = useState("sop");
  const [uploadFile, setUploadFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef(null);

  // Research state
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [latestFollowUps, setLatestFollowUps] = useState([]);
  const [queryInput, setQueryInput] = useState("");
  const [researchBusy, setResearchBusy] = useState(false);
  const [autoExecute, setAutoExecute] = useState(() => {
    try {
      return localStorage.getItem(AUTO_EXECUTE_STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });

  // Voice mic dictation state
  const [isListening, setIsListening] = useState(false);
  const recognitionRef = useRef(null);

  // Insights & Actions state
  const [suggestions, setSuggestions] = useState([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [insightsRefreshing, setInsightsRefreshing] = useState(false);
  const [actions, setActions] = useState([]);
  const [actionBusyId, setActionBusyId] = useState(null);

  const toggleExecutionMode = (nextAuto) => {
    setAutoExecute(nextAuto);
    try {
      localStorage.setItem(AUTO_EXECUTE_STORAGE_KEY, String(Boolean(nextAuto)));
    } catch {
      // ignore storage failure
    }
  };

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort();
        } catch {
          // ignore cleanup error
        }
      }
    };
  }, []);

  const toggleVoiceMic = () => {
    if (!SpeechRecognitionAPI) return;
    if (isListening && recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        setIsListening(false);
      }
      return;
    }

    setError("");
    const recognition = new SpeechRecognitionAPI();
    recognition.lang = user?.country === "GB" ? "en-GB" : "en-US";
    recognition.interimResults = true;
    recognition.continuous = false;

    const baseText = queryInput.trim();
    recognition.onstart = () => setIsListening(true);
    recognition.onresult = (event) => {
      let transcript = "";
      for (let i = 0; i < event.results.length; i += 1) {
        transcript += event.results[i][0]?.transcript || "";
      }
      const clean = transcript.trim();
      setQueryInput(baseText ? `${baseText} ${clean}` : clean);
    };
    recognition.onerror = (event) => {
      if (event?.error && event.error !== "no-speech" && event.error !== "aborted") {
        setError(`Voice input error: ${event.error}`);
      }
      setIsListening(false);
    };
    recognition.onend = () => {
      setIsListening(false);
    };

    recognitionRef.current = recognition;
    try {
      recognition.start();
    } catch {
      setIsListening(false);
    }
  };

  const flashNotice = (msg) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 4000);
  };

  const loadVaultAndMeta = useCallback(async () => {
    if (!hasAccess) return;
    setDocsLoading(true);
    try {
      const [docData, sesData, actData, snapData] = await Promise.all([
        enterpriseCopilotApi.listDocuments({
          ...(docCategoryFilter !== "all" ? { category: docCategoryFilter } : {}),
          ...(docSearch.trim() ? { search: docSearch.trim() } : {}),
        }),
        enterpriseCopilotApi.listSessions(),
        enterpriseCopilotApi.listActions(),
        enterpriseCopilotApi.getMetricsSnapshot(),
      ]);
      setDocuments(docData.documents || []);
      setSessions(sesData.sessions || []);
      setActions(actData.actions || []);
      if (snapData?.live_metrics_summary) setSnapshot(snapData.live_metrics_summary);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setDocsLoading(false);
    }
  }, [hasAccess, docCategoryFilter, docSearch]);

  useEffect(() => {
    loadVaultAndMeta();
  }, [loadVaultAndMeta]);

  const handleSelectSession = async (sessionId) => {
    setError("");
    try {
      const data = await enterpriseCopilotApi.getSession(sessionId);
      setActiveSessionId(data.id);
      setMessages(data.messages || []);
      setLatestFollowUps([]);
    } catch (e) {
      setError(errorText(e));
    }
  };

  const handleNewSession = () => {
    setActiveSessionId(null);
    setMessages([]);
    setLatestFollowUps([]);
    setError("");
  };

  const handleRunResearch = async (e, overridePrompt = null) => {
    if (e) e.preventDefault();
    const cleanQuery = (overridePrompt !== null ? overridePrompt : queryInput).trim();
    if (!cleanQuery || researchBusy) return;

    setResearchBusy(true);
    setError("");
    const optimisticMsg = { id: `tmp-${Date.now()}`, role: "user", content: cleanQuery, citations: [], proposed_actions: [] };
    setMessages((prev) => [...prev, optimisticMsg]);
    if (overridePrompt === null) setQueryInput("");

    try {
      const data = await enterpriseCopilotApi.runResearch({
        query: cleanQuery,
        session_id: activeSessionId,
        auto_execute: autoExecute,
      });
      setActiveSessionId(data.session_id);
      if (data.live_metrics_summary) setSnapshot(data.live_metrics_summary);
      setLatestFollowUps(Array.isArray(data.suggestions) ? data.suggestions : []);
      const assistantMsg = {
        id: `asst-${Date.now()}`,
        role: "assistant",
        content: data.answer,
        citations: data.citations || [],
        proposed_actions: data.proposed_actions || [],
      };
      setMessages((prev) => [...prev, assistantMsg]);
      const [sesData, actData] = await Promise.all([
        enterpriseCopilotApi.listSessions(),
        enterpriseCopilotApi.listActions(),
      ]);
      setSessions(sesData.sessions || []);
      setActions(actData.actions || []);
    } catch (err) {
      setError(errorText(err));
      setMessages((prev) => prev.filter((m) => m.id !== optimisticMsg.id));
    } finally {
      setResearchBusy(false);
    }
  };

  const handleUploadDoc = async (e) => {
    e.preventDefault();
    if (!uploadFile) {
      setError("Please select a .pdf, .docx, .csv, or .txt file to upload.");
      return;
    }
    setUploading(true);
    setError("");
    try {
      const created = await enterpriseCopilotApi.uploadDocument({
        file: uploadFile,
        title: uploadTitle.trim(),
        category: uploadCategory,
      });
      setUploadTitle("");
      setUploadFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      flashNotice(`Uploaded "${created.title}" (${created.chunk_count} indexed chunks).`);
      await loadVaultAndMeta();
      if (created?.status === "ready") {
        setInsightsRefreshing(true);
        enterpriseCopilotApi
          .runStrategicAnalysis()
          .then(async (analysisData) => {
            if (analysisData?.suggestions) setSuggestions(analysisData.suggestions);
            if (analysisData?.live_metrics_summary) setSnapshot(analysisData.live_metrics_summary);
            const actData = await enterpriseCopilotApi.listActions();
            setActions(actData.actions || []);
          })
          .catch(() => {
            // non-blocking background refresh
          })
          .finally(() => {
            setInsightsRefreshing(false);
          });
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDoc = async (doc) => {
    if (!window.confirm(`Delete "${doc.title}" from the Enterprise Document Vault?`)) return;
    setError("");
    try {
      await enterpriseCopilotApi.deleteDocument(doc.id);
      flashNotice(`Deleted "${doc.title}".`);
      await loadVaultAndMeta();
    } catch (err) {
      setError(errorText(err));
    }
  };

  const handleRunStrategicAnalysis = async () => {
    setAnalyzing(true);
    setError("");
    try {
      const data = await enterpriseCopilotApi.runStrategicAnalysis();
      setSuggestions(data.suggestions || []);
      if (data.live_metrics_summary) setSnapshot(data.live_metrics_summary);
      const actData = await enterpriseCopilotApi.listActions();
      setActions(actData.actions || []);
      flashNotice("Strategic analysis complete.");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setAnalyzing(false);
    }
  };

  const updateActionStatusInUI = (actionId, updatedAction) => {
    setMessages((prev) =>
      prev.map((m) => ({
        ...m,
        proposed_actions: (m.proposed_actions || []).map((a) =>
          a.action_id === actionId ? { ...a, status: updatedAction.status, result_summary: updatedAction.result_summary } : a
        ),
      }))
    );
    setSuggestions((prev) =>
      prev.map((s) =>
        s.recommended_action?.action_id === actionId
          ? {
              ...s,
              recommended_action: {
                ...s.recommended_action,
                status: updatedAction.status,
                result_summary: updatedAction.result_summary,
              },
            }
          : s
      )
    );
    setActions((prev) => prev.map((a) => (a.id === actionId ? updatedAction : a)));
  };

  const handleApproveAction = async (actionId) => {
    setActionBusyId(actionId);
    setError("");
    try {
      const res = await enterpriseCopilotApi.executeAction(actionId);
      if (res?.action) updateActionStatusInUI(actionId, res.action);
      flashNotice(res?.summary || "Action executed cleanly.");
    } catch (err) {
      setError(errorText(err));
      const actData = await enterpriseCopilotApi.listActions();
      setActions(actData.actions || []);
    } finally {
      setActionBusyId(null);
    }
  };

  const handleRejectAction = async (actionId) => {
    setActionBusyId(actionId);
    setError("");
    try {
      const res = await enterpriseCopilotApi.rejectAction(actionId, "Rejected from Enterprise Copilot.");
      if (res?.action) updateActionStatusInUI(actionId, res.action);
      flashNotice("Proposed action rejected.");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setActionBusyId(null);
    }
  };

  if (!hasAccess) {
    return (
      <OwnerLayout
        title="Enterprise Copilot"
        subtitle="UK & USA Large Client Document Vault & Grounded AI Operations"
      >
        <div
          style={{
            background: "#fff",
            border: "1px solid #f0e8f1",
            borderRadius: 18,
            padding: 36,
            maxWidth: 640,
            margin: "24px auto",
            textAlign: "center",
          }}
        >
          <div
            style={{
              width: 56,
              height: 56,
              borderRadius: "50%",
              background: "#fdf4ff",
              color: "#a21caf",
              display: "grid",
              placeItems: "center",
              margin: "0 auto 14px",
              fontSize: 24,
            }}
          >
            <FiLock />
          </div>
          <h2 style={{ margin: "0 0 8px", color: "#292331", fontSize: 20 }}>
            Enterprise Copilot Restricted
          </h2>
          <p style={{ margin: 0, color: "#6b6478", fontSize: 14, lineHeight: 1.6 }}>
            Enterprise Copilot (Document Vault RAG, Strategic Insights, and Guarded Operations Actions) is
            exclusively available for approved <strong>United Kingdom (UK)</strong> and{" "}
            <strong>United States (USA)</strong> Large Client accounts. Contact Rides AI SuperAdmin support if your
            organization qualifies for enterprise onboarding.
          </p>
        </div>
      </OwnerLayout>
    );
  }

  const currency = snapshot?.currency || (user?.country === "GB" ? "£" : "$");

  return (
    <OwnerLayout
      title="Enterprise Copilot"
      subtitle="Grounded research across your private Document Vault & live PostgreSQL operations — with guarded action approvals."
      action={
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <div className="ec-mode-wrap" role="group" aria-label="Copilot Execution Mode">
            <button
              type="button"
              onClick={() => toggleExecutionMode(false)}
              className={`ec-mode-btn ${!autoExecute ? "on" : ""}`}
              title="Ask for approval before executing actions"
            >
              Supervised: Ask First
            </button>
            <button
              type="button"
              onClick={() => toggleExecutionMode(true)}
              className={`ec-mode-btn auto ${autoExecute ? "on" : ""}`}
              title="Automatically run safe actions during chat turns"
            >
              ⚡ Autopilot: Auto-Run Actions
            </button>
          </div>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "6px 12px",
              borderRadius: 999,
              background: "#fdf4ff",
              border: "1px solid #f0abfc",
              color: "#86198f",
              fontSize: 12,
              fontWeight: 750,
            }}
          >
            <FiShield size={14} /> UK / USA Large Client Vault
          </span>
        </div>
      }
    >
      <style>{css}</style>

      {notice && (
        <div
          role="status"
          style={{
            background: "#ecfdf5",
            border: "1px solid #a7f3d0",
            color: "#065f46",
            padding: "10px 14px",
            borderRadius: 12,
            fontSize: 13.5,
            fontWeight: 600,
            marginBottom: 14,
          }}
        >
          {notice}
        </div>
      )}
      {error && (
        <div className="ad-alert" role="alert" style={{ marginBottom: 14 }}>
          {error}
        </div>
      )}

      {/* Live Compact Operational Strip */}
      <div className="ec-kpi-grid">
        <div className="ec-kpi">
          <div className="ec-kpi-lbl">Vault Documents</div>
          <div className="ec-kpi-val">{documents.length}</div>
          <div className="ec-kpi-sub">
            {documents.reduce((acc, d) => acc + Number(d.chunk_count || 0), 0)} indexed chunks
          </div>
        </div>
        <div className="ec-kpi">
          <div className="ec-kpi-lbl">30-Day Revenue</div>
          <div className="ec-kpi-val">
            {currency}
            {Number(snapshot?.revenue_30d || 0).toLocaleString()}
          </div>
          <div className="ec-kpi-sub">{snapshot?.orders_30d || 0} active orders</div>
        </div>
        <div className="ec-kpi">
          <div className="ec-kpi-lbl">Open Dispatch Queue</div>
          <div className="ec-kpi-val">{snapshot?.dispatch?.active_tickets ?? 0}</div>
          <div className="ec-kpi-sub">{snapshot?.dispatch?.urgent_tickets ?? 0} urgent tickets</div>
        </div>
        <div className="ec-kpi">
          <div className="ec-kpi-lbl">CRM &amp; Stock Alerts</div>
          <div className="ec-kpi-val">
            {(snapshot?.crm?.overdue_followups ?? 0) + (snapshot?.low_stock_alerts?.length ?? 0)}
          </div>
          <div className="ec-kpi-sub">
            {snapshot?.crm?.overdue_followups ?? 0} overdue · {snapshot?.low_stock_alerts?.length ?? 0} low stock
          </div>
        </div>
      </div>

      {/* 3-Tab Navigation */}
      <div className="ec-tabs" role="tablist">
        <button
          type="button"
          className={`ec-tab ${tab === "research" ? "on" : ""}`}
          onClick={() => setTab("research")}
        >
          <FiMessageSquare size={15} /> Research &amp; Actions Chat
        </button>
        <button
          type="button"
          className={`ec-tab ${tab === "vault" ? "on" : ""}`}
          onClick={() => setTab("vault")}
        >
          <FiFolder size={15} /> Document Vault ({documents.length})
        </button>
        <button
          type="button"
          className={`ec-tab ${tab === "insights" ? "on" : ""}`}
          onClick={() => setTab("insights")}
        >
          <FiZap size={15} /> Proactive Insights &amp; Action Log ({actions.length})
          {insightsRefreshing && (
            <span
              style={{
                fontSize: 10.5,
                fontWeight: 800,
                padding: "2px 7px",
                borderRadius: 999,
                background: "#fffbeb",
                color: "#b45309",
                border: "1px solid #fde68a",
              }}
            >
              Updating...
            </span>
          )}
        </button>
      </div>

      {/* TAB 1: RESEARCH & ACTIONS CHAT */}
      {tab === "research" && (
        <div className="ec-chat-grid">
          <div className="ec-panel">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <strong style={{ fontSize: 13.5, color: "#292331" }}>Research Sessions</strong>
              <button
                type="button"
                onClick={handleNewSession}
                className="ec-btn"
                style={{ padding: "5px 10px", fontSize: 12 }}
              >
                <FiPlus size={13} /> New
              </button>
            </div>
            <div style={{ display: "grid", gap: 6 }}>
              {sessions.length === 0 ? (
                <div style={{ fontSize: 12.5, color: "#898493", padding: "8px 0" }}>
                  No saved threads yet. Ask a question to start.
                </div>
              ) : (
                sessions.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => handleSelectSession(s.id)}
                    className={`ec-ses-item ${activeSessionId === s.id ? "on" : ""}`}
                  >
                    <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {s.title}
                    </span>
                  </button>
                ))
              )}
            </div>
          </div>

          <div className="ec-panel">
            <div style={{ marginBottom: 14, display: "flex", gap: 8, flexWrap: "wrap" }}>
              {QUICK_PROMPTS.map((qp, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => handleRunResearch(null, qp)}
                  disabled={researchBusy}
                  style={{
                    border: "1px solid #f0abfc",
                    background: "#fdf4ff",
                    color: "#86198f",
                    borderRadius: 999,
                    padding: "5px 11px",
                    fontSize: 12,
                    fontWeight: 600,
                    cursor: "pointer",
                  }}
                >
                  {qp.length > 56 ? `${qp.slice(0, 56)}...` : qp}
                </button>
              ))}
            </div>

            <div style={{ minHeight: 280, maxHeight: 520, overflowY: "auto", paddingRight: 4, marginBottom: 14 }}>
              {messages.length === 0 ? (
                <div style={{ textAlign: "center", padding: "48px 16px", color: "#898493" }}>
                  <FiCpu size={30} style={{ color: "#d946ef", marginBottom: 8 }} />
                  <div style={{ fontWeight: 700, color: "#292331", marginBottom: 4 }}>
                    Ask across your private Document Vault &amp; Live Operations
                  </div>
                  <div style={{ fontSize: 13 }}>
                    Responses cite exact uploaded contracts, SOPs, or pricing sheets and ask for your approval before
                    executing any CRM, Dispatch, Knowledge Base, or Webhook action.
                  </div>
                </div>
              ) : (
                messages.map((m) => (
                  <div key={m.id} className={`ec-msg ${m.role}`}>
                    <div style={{ fontSize: 11, fontWeight: 800, color: "#86198f", textTransform: "uppercase", marginBottom: 4 }}>
                      {m.role === "user" ? "You" : "Enterprise Copilot"}
                    </div>
                    <div style={{ fontSize: 14, lineHeight: 1.6, color: "#292331", whiteSpace: "pre-wrap" }}>
                      {m.content}
                    </div>

                    {Array.isArray(m.citations) && m.citations.length > 0 && (
                      <div style={{ marginTop: 10, display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {m.citations.map((c, cIdx) => (
                          <span key={cIdx} className="ec-cite" title={c.excerpt || ""}>
                            <FiFileText size={12} /> {c.title}
                          </span>
                        ))}
                      </div>
                    )}

                    {Array.isArray(m.proposed_actions) &&
                      m.proposed_actions.map((act) => (
                        <div key={act.action_id} className="ec-action-card">
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                            <div>
                              <div style={{ fontWeight: 750, fontSize: 13.5, color: "#292331" }}>{act.title}</div>
                              <div style={{ fontSize: 12, color: "#6b6478" }}>
                                Action: <code>{act.action_type}</code> · {act.rationale}
                              </div>
                            </div>
                            <span className={`ec-badge ${act.status || "proposed"}`}>
                              {act.auto_executed && act.status === "executed"
                                ? "AUTO-EXECUTED"
                                : act.status || "proposed"}
                            </span>
                          </div>
                          {act.result_summary && (
                            <div
                              style={{
                                fontSize: 12.5,
                                fontWeight: 600,
                                color:
                                  act.status === "failed"
                                    ? "#b91c1c"
                                    : act.status === "rejected"
                                    ? "#6b6478"
                                    : "#047857",
                              }}
                            >
                              {act.result_summary}
                            </div>
                          )}
                          {(act.status || "proposed") === "proposed" && (
                            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                              <button
                                type="button"
                                className="ec-btn ec-btn-approve"
                                disabled={actionBusyId === act.action_id}
                                onClick={() => handleApproveAction(act.action_id)}
                              >
                                <FiCheckCircle size={14} />{" "}
                                {actionBusyId === act.action_id ? "Executing..." : "Approve & Run"}
                              </button>
                              <button
                                type="button"
                                className="ec-btn ec-btn-reject"
                                disabled={actionBusyId === act.action_id}
                                onClick={() => handleRejectAction(act.action_id)}
                              >
                                <FiXCircle size={14} /> Reject
                              </button>
                            </div>
                          )}
                        </div>
                      ))}
                  </div>
                ))
              )}
            </div>

            {latestFollowUps.length > 0 && (
              <div
                style={{
                  background: "#faf7fb",
                  border: "1px solid #f0e8f1",
                  borderRadius: 12,
                  padding: "10px 14px",
                  marginBottom: 12,
                }}
              >
                <div style={{ fontSize: 11.5, fontWeight: 800, color: "#86198f", marginBottom: 4 }}>
                  PROACTIVE NEXT STEPS
                </div>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: "#4a4358", display: "grid", gap: 3 }}>
                  {latestFollowUps.map((s, idx) => (
                    <li key={idx}>{s}</li>
                  ))}
                </ul>
              </div>
            )}

            <form onSubmit={(e) => handleRunResearch(e)} style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <input
                className="ec-input"
                value={queryInput}
                onChange={(e) => setQueryInput(e.target.value)}
                placeholder={
                  isListening
                    ? "Listening... speak your question or command"
                    : "Ask across contracts, SOPs, inventory alerts, CRM VIPs, or request a guarded action..."
                }
                disabled={researchBusy}
              />
              {SpeechRecognitionAPI && (
                <button
                  type="button"
                  onClick={toggleVoiceMic}
                  disabled={researchBusy}
                  title={isListening ? "Stop listening" : "Speak command to Enterprise Copilot"}
                  aria-label={isListening ? "Stop listening" : "Start voice command"}
                  className={`ec-mic-btn ${isListening ? "listening" : ""}`}
                >
                  {isListening ? <FiMicOff size={17} /> : <FiMic size={17} />}
                </button>
              )}
              <button type="submit" className="ec-btn ec-btn-primary" disabled={researchBusy || !queryInput.trim()}>
                <FiSend size={14} /> {researchBusy ? "Researching..." : "Ask Copilot"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* TAB 2: DOCUMENT VAULT */}
      {tab === "vault" && (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(280px, 360px) minmax(0, 1fr)", gap: 16, alignItems: "start" }}>
          <form className="ec-panel" onSubmit={handleUploadDoc} style={{ display: "grid", gap: 12 }}>
            <div>
              <h3 style={{ margin: "0 0 4px", fontSize: 16 }}>Upload Enterprise Document</h3>
              <p style={{ margin: 0, fontSize: 12.5, color: "#898493" }}>
                Supports PDF, DOCX, CSV, and TXT up to 10 MB. Files stay strictly isolated to your business.
              </p>
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12.5, fontWeight: 700, marginBottom: 5 }}>Document Title</label>
              <input
                className="ec-input"
                value={uploadTitle}
                onChange={(e) => setUploadTitle(e.target.value)}
                placeholder="e.g. UK Wholesale SLA 2026 (optional)"
              />
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12.5, fontWeight: 700, marginBottom: 5 }}>Category</label>
              <select
                className="ec-input"
                value={uploadCategory}
                onChange={(e) => setUploadCategory(e.target.value)}
              >
                {CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label style={{ display: "block", fontSize: 12.5, fontWeight: 700, marginBottom: 5 }}>
                Select File (.pdf, .docx, .csv, .txt)
              </label>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.docx,.csv,.txt"
                onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                style={{ fontSize: 13 }}
              />
            </div>
            <button type="submit" className="ec-btn ec-btn-primary" disabled={uploading}>
              <FiUpload size={14} /> {uploading ? "Parsing & Chunking..." : "Upload & Index Document"}
            </button>
          </form>

          <div className="ec-panel">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 14 }}>
              <h3 style={{ margin: 0, fontSize: 16 }}>Indexed Vault Documents</h3>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <input
                  className="ec-input"
                  style={{ width: 190 }}
                  value={docSearch}
                  onChange={(e) => setDocSearch(e.target.value)}
                  placeholder="Search docs..."
                />
                <select
                  className="ec-input"
                  style={{ width: 170 }}
                  value={docCategoryFilter}
                  onChange={(e) => setDocCategoryFilter(e.target.value)}
                >
                  <option value="all">All Categories</option>
                  {CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {docsLoading ? (
              <div style={{ padding: 20, color: "#898493", fontSize: 13.5 }}>Loading vault documents...</div>
            ) : documents.length === 0 ? (
              <div style={{ padding: 32, textAlign: "center", color: "#898493" }}>
                <FiBookOpen size={28} style={{ marginBottom: 6 }} />
                <div>No documents uploaded yet. Upload an SOP, contract, pricing CSV, or policy file to begin.</div>
              </div>
            ) : (
              <div style={{ display: "grid", gap: 10 }}>
                {documents.map((doc) => (
                  <div
                    key={doc.id}
                    style={{
                      border: "1px solid #f0e8f1",
                      borderRadius: 12,
                      padding: 14,
                      background: "#faf9fc",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      gap: 12,
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 4 }}>
                        <strong style={{ fontSize: 14.5, color: "#292331" }}>{doc.title}</strong>
                        <span className="ec-badge cat">{doc.category}</span>
                        <span className={`ec-badge ${doc.status}`}>{doc.status}</span>
                        <span style={{ fontSize: 11.5, color: "#6b6478", fontWeight: 600 }}>
                          {doc.file_type?.toUpperCase()} · {formatBytes(doc.file_size)} · {doc.chunk_count} chunks
                        </span>
                      </div>
                      {doc.text_preview && (
                        <div style={{ fontSize: 12.5, color: "#6b6478", lineHeight: 1.5 }}>{doc.text_preview}</div>
                      )}
                    </div>
                    <button
                      type="button"
                      className="ec-btn ec-btn-reject"
                      style={{ padding: "6px 10px", flexShrink: 0 }}
                      onClick={() => handleDeleteDoc(doc)}
                    >
                      <FiTrash2 size={13} /> Delete
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: PROACTIVE INSIGHTS & ACTION LOG */}
      {tab === "insights" && (
        <div style={{ display: "grid", gap: 18 }}>
          <div className="ec-panel">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 14 }}>
              <div>
                <h3 style={{ margin: "0 0 4px", fontSize: 16 }}>Proactive Strategic Insights</h3>
                <p style={{ margin: 0, fontSize: 13, color: "#898493" }}>
                  Synthesizes your uploaded vault documents with live revenue, inventory, dispatch, and CRM signals.
                </p>
              </div>
              <button
                type="button"
                className="ec-btn ec-btn-primary"
                disabled={analyzing}
                onClick={handleRunStrategicAnalysis}
              >
                <FiActivity size={14} /> {analyzing ? "Analyzing Vault & Ops..." : "Run Strategic Analysis"}
              </button>
            </div>

            {suggestions.length === 0 ? (
              <div style={{ padding: 24, textAlign: "center", color: "#898493", fontSize: 13.5 }}>
                Click <strong>Run Strategic Analysis</strong> to generate 3–5 prioritized recommendations with one-click
                guarded actions.
              </div>
            ) : (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(280px,1fr))", gap: 12 }}>
                {suggestions.map((s, idx) => (
                  <div
                    key={idx}
                    style={{
                      border: "1px solid #f0e8f1",
                      borderRadius: 14,
                      padding: 15,
                      background: "#faf9fc",
                      display: "flex",
                      flexDirection: "column",
                      gap: 8,
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
                      <strong style={{ fontSize: 14, color: "#292331" }}>{s.title}</strong>
                      <span className={`ec-badge ${s.priority || "medium"}`}>{s.priority || "medium"}</span>
                    </div>
                    <div style={{ fontSize: 13, color: "#4a4358", lineHeight: 1.5 }}>{s.rationale}</div>
                    <div style={{ fontSize: 11.5, color: "#86198f", fontWeight: 650 }}>Source: {s.source_doc}</div>

                    {s.recommended_action && (
                      <div className="ec-action-card" style={{ marginTop: "auto" }}>
                        <div style={{ fontSize: 12.5, fontWeight: 700, color: "#292331" }}>
                          {s.recommended_action.title}
                        </div>
                        {s.recommended_action.result_summary && (
                          <div
                            style={{
                              fontSize: 12,
                              fontWeight: 600,
                              color:
                                s.recommended_action.status === "failed"
                                  ? "#b91c1c"
                                  : s.recommended_action.status === "rejected"
                                  ? "#6b6478"
                                  : "#047857",
                            }}
                          >
                            {s.recommended_action.result_summary}
                          </div>
                        )}
                        {(s.recommended_action.status || "proposed") === "proposed" ? (
                          <div style={{ display: "flex", gap: 8 }}>
                            <button
                              type="button"
                              className="ec-btn ec-btn-approve"
                              style={{ padding: "6px 10px", fontSize: 12 }}
                              disabled={actionBusyId === s.recommended_action.action_id}
                              onClick={() => handleApproveAction(s.recommended_action.action_id)}
                            >
                              <FiCheckCircle size={13} /> Approve &amp; Run
                            </button>
                            <button
                              type="button"
                              className="ec-btn ec-btn-reject"
                              style={{ padding: "6px 10px", fontSize: 12 }}
                              disabled={actionBusyId === s.recommended_action.action_id}
                              onClick={() => handleRejectAction(s.recommended_action.action_id)}
                            >
                              <FiXCircle size={13} /> Reject
                            </button>
                          </div>
                        ) : (
                          <span className={`ec-badge ${s.recommended_action.status}`}>
                            {s.recommended_action.status}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="ec-panel">
            <h3 style={{ margin: "0 0 12px", fontSize: 16 }}>Guarded Action Audit Log</h3>
            {actions.length === 0 ? (
              <div style={{ color: "#898493", fontSize: 13 }}>No proposed or executed Copilot actions yet.</div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                  <thead>
                    <tr style={{ textAlign: "left", borderBottom: "1px solid #f0e8f1", color: "#898493", fontSize: 12 }}>
                      <th style={{ padding: "8px 10px" }}>Action</th>
                      <th style={{ padding: "8px 10px" }}>Type</th>
                      <th style={{ padding: "8px 10px" }}>Status</th>
                      <th style={{ padding: "8px 10px" }}>Result Summary</th>
                      <th style={{ padding: "8px 10px" }}>Decision</th>
                    </tr>
                  </thead>
                  <tbody>
                    {actions.map((a) => (
                      <tr key={a.id} style={{ borderBottom: "1px solid #f8f5fa" }}>
                        <td style={{ padding: "10px", fontWeight: 650, color: "#292331" }}>{a.title}</td>
                        <td style={{ padding: "10px" }}>
                          <code>{a.action_type}</code>
                        </td>
                        <td style={{ padding: "10px" }}>
                          <span className={`ec-badge ${a.status}`}>{a.status}</span>
                        </td>
                        <td style={{ padding: "10px", color: "#4a4358" }}>{a.result_summary || a.rationale || "—"}</td>
                        <td style={{ padding: "10px" }}>
                          {a.status === "proposed" ? (
                            <div style={{ display: "flex", gap: 6 }}>
                              <button
                                type="button"
                                className="ec-btn ec-btn-approve"
                                style={{ padding: "5px 9px", fontSize: 11.5 }}
                                disabled={actionBusyId === a.id}
                                onClick={() => handleApproveAction(a.id)}
                              >
                                Approve &amp; Run
                              </button>
                              <button
                                type="button"
                                className="ec-btn ec-btn-reject"
                                style={{ padding: "5px 9px", fontSize: 11.5 }}
                                disabled={actionBusyId === a.id}
                                onClick={() => handleRejectAction(a.id)}
                              >
                                Reject
                              </button>
                            </div>
                          ) : (
                            <span style={{ fontSize: 12, color: "#898493" }}>
                              {a.executed_by || "—"}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </OwnerLayout>
  );
}
