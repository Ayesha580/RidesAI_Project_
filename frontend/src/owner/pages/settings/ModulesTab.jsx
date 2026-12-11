import { useState } from "react";
import { FiKey, FiSliders } from "react-icons/fi";
import { useAuth } from "../../../context/AuthContext";
import { errorText } from "../../../api/axiosClient";
import { updateModulesToggle } from "../../../api/crmEmsApi";
import "../../../styles/crmEms.css";

export default function ModulesTab() {
  const { user, loadMe } = useAuth();
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const [err, setErr] = useState("");

  const crmOn = Boolean(user?.module_toggles?.crm_enabled ?? true);
  const emsOn = Boolean(user?.module_toggles?.ems_enabled ?? true);

  const handleToggle = async (field, nextVal) => {
    setSaving(true);
    setNotice("");
    setErr("");
    try {
      await updateModulesToggle({ [field]: nextVal });
      await loadMe();
      setNotice("Module settings updated. Sidebar navigation refreshed.");
    } catch (e) {
      setErr(errorText(e, "Could not update module setting."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="se-stack" style={{ maxWidth: 760 }}>
      {notice && <div className="se-ok">{notice}</div>}
      {err && <div className="rcm-badge rcm-badge-danger" style={{ padding: "10px 14px" }}>{err}</div>}

      <div className="se-card">
        <h3 style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <FiSliders size={17} color="#a94acb" /> Modular Add-Ons
        </h3>
        <p className="se-sub">
          Enable or hide optional CRM and Staff EMS workspace modules for your team anytime.
        </p>

        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="rcm-toggle-row">
            <div>
              <strong>Customer CRM &amp; Follow-Ups Module</strong>
              <div style={{ fontSize: 12.5, color: "#7c7587", marginTop: 2 }}>
                VIP customer segmentation, custom relationship tags, internal notes, and follow-up reminders.
              </div>
            </div>
            <button
              type="button"
              disabled={saving}
              className={`rcm-switch ${crmOn ? "on" : ""}`}
              aria-label="Toggle CRM Module"
              onClick={() => handleToggle("crm_enabled", !crmOn)}
            >
              <span className="rcm-switch-knob" />
            </button>
          </div>

          <div className="rcm-toggle-row">
            <div>
              <strong>EMS, Staff Shifts &amp; Turnaround Module</strong>
              <div style={{ fontSize: 12.5, color: "#7c7587", marginTop: 2 }}>
                Live shift roster, 1-click check-in/out attendance, and cross-department turnaround analytics.
              </div>
            </div>
            <button
              type="button"
              disabled={saving}
              className={`rcm-switch ${emsOn ? "on" : ""}`}
              aria-label="Toggle EMS Module"
              onClick={() => handleToggle("ems_enabled", !emsOn)}
            >
              <span className="rcm-switch-knob" />
            </button>
          </div>
        </div>
      </div>

      <div className="se-card">
        <h3 style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <FiKey size={17} color="#a94acb" /> Assisted Custom API Integration
        </h3>
        <p className="se-sub" style={{ marginBottom: 8 }}>
          Two-way REST integration (`/api/v1/external/`) is included in your plan for custom POS/ERP bridges.
        </p>
        <div
          style={{
            background: "#faf9fc",
            border: "1px solid #f0e8f1",
            borderRadius: 12,
            padding: "12px 14px",
            fontSize: 13.5,
            color: "#4d4558",
            lineHeight: 1.55,
          }}
        >
          Developer API keys (`rk_live_...`) are provisioned and rotated securely by the{" "}
          <strong>Rides AI SuperAdmin team</strong> on request so credentials stay audited and protected.
        </div>
      </div>
    </div>
  );
}
