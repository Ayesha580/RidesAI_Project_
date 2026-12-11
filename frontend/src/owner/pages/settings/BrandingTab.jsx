import { useEffect, useRef, useState } from "react";
import { errorText } from "../../../api/axiosClient";
import { brandingApi, resolveMediaUrl } from "../../../api/brandingApi";
import { useAuth } from "../../../context/AuthContext";
import { formatCompanyMoney } from "../../../constants/currency";

const DEFAULT_PRIMARY = "#ff77ff";
const DEFAULT_ACCENT = "#c026d3";
const POWERED_BY = "Powered by Rides Technologies";
const BASE64_HINT =
  "Please upload the image file using the Upload button instead of pasting a base64 image string.";
const isDataUri = (v) => /^data:/i.test(String(v || "").trim());

const ASSET_FIELD_MAP = {
  logo: "brand_logo_url",
  favicon: "brand_favicon_url",
  widget_avatar: "widget_avatar_url",
};

const COUNTRY_NAMES = {
  US: "United States (USA)",
  GB: "United Kingdom (UK)",
  PK: "Pakistan",
};

function ImageUploadField({
  id,
  label,
  assetType,
  value,
  onChangeUrl,
  onUpload,
  uploading,
  disabled = false,
  accept = ".png,.jpg,.jpeg,.webp",
  hint = "PNG, JPG or WEBP · Max 2 MB",
  square = true,
}) {
  const fileRef = useRef(null);
  const isBase64 = isDataUri(value);
  const resolved = isBase64 ? "" : resolveMediaUrl(value);

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || disabled) return;
    onUpload(assetType, file);
  };

  return (
    <div className="se-field">
      <label htmlFor={id}>{label}</label>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 12,
          padding: 10,
          border: `1px solid ${isBase64 ? "#ef4444" : "var(--ol-border, #ececf1)"}`,
          borderRadius: 12,
          background: disabled ? "#f8fafc" : "#fcfcfd",
          flexWrap: "wrap",
        }}
      >
        <div
          style={{
            width: 52,
            height: 52,
            borderRadius: square ? 10 : "50%",
            border: "1px dashed #cbd5e1",
            background: "#ffffff",
            display: "grid",
            placeItems: "center",
            overflow: "hidden",
            flexShrink: 0,
            color: "#94a3b8",
            fontSize: 18,
          }}
        >
          {resolved ? (
            <img
              src={resolved}
              alt={label}
              style={{ width: "100%", height: "100%", objectFit: "contain", padding: 3 }}
            />
          ) : (
            <span>🖼️</span>
          )}
        </div>

        <div style={{ flex: 1, minWidth: 160, display: "flex", flexDirection: "column", gap: 6 }}>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input
              id={id}
              ref={fileRef}
              type="file"
              accept={accept}
              disabled={disabled || uploading}
              onChange={handleFileChange}
              style={{ display: "none" }}
            />
            <button
              type="button"
              disabled={disabled || uploading}
              onClick={() => fileRef.current?.click()}
              style={{
                border: "1px solid #d946ef",
                background: disabled ? "#f1f5f9" : "#fdf4ff",
                color: disabled ? "#94a3b8" : "#86198f",
                borderRadius: 8,
                padding: "6px 12px",
                fontSize: 12.5,
                fontWeight: 700,
                cursor: disabled || uploading ? "not-allowed" : "pointer",
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
              }}
            >
              {uploading ? "⏳ Uploading..." : resolved ? "Replace Image" : "Upload Image"}
            </button>

            {Boolean(resolved || isBase64) && !disabled && (
              <button
                type="button"
                disabled={uploading}
                onClick={() => onChangeUrl("")}
                style={{
                  border: "1px solid #fecaca",
                  background: "#fef2f2",
                  color: "#b91c1c",
                  borderRadius: 8,
                  padding: "6px 10px",
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                {isBase64 ? "Clear" : "Remove"}
              </button>
            )}
          </div>
          <small style={{ margin: 0 }}>{hint}</small>
        </div>
      </div>

      {isBase64 && (
        <small
          role="alert"
          style={{
            display: "block",
            marginTop: 5,
            color: "#b91c1c",
            fontWeight: 600,
            fontSize: 12,
          }}
        >
          {BASE64_HINT}
        </small>
      )}
    </div>
  );
}

export default function BrandingTab() {
  const { user, refreshUser } = useAuth();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uploadingAsset, setUploadingAsset] = useState("");
  const [ok, setOk] = useState("");
  const [error, setError] = useState("");
  const [fullEnabled, setFullEnabled] = useState(false);
  const [country, setCountry] = useState(user?.country || "US");

  const [form, setForm] = useState({
    brand_display_name: "",
    brand_logo_url: "",
    brand_favicon_url: "",
    brand_phone: "",
    brand_address: "",
    brand_primary_color: DEFAULT_PRIMARY,
    brand_accent_color: DEFAULT_ACCENT,
    ai_assistant_name: "",
    widget_avatar_url: "",
    widget_welcome_text: "",
    receipt_header: "",
    receipt_footer: "",
    tax_id_label: "",
    social_links: {
      website: "",
      instagram: "",
      support: "",
    },
  });

  useEffect(() => {
    let cancelled = false;
    brandingApi
      .get()
      .then(({ data }) => {
        if (cancelled || !data) return;
        setFullEnabled(Boolean(data.full_branding_enabled));
        setCountry(data.country || user?.country || "US");
        setForm({
          brand_display_name: data.brand_display_name || "",
          brand_logo_url: isDataUri(data.brand_logo_url) ? "" : data.brand_logo_url || "",
          brand_favicon_url: isDataUri(data.brand_favicon_url) ? "" : data.brand_favicon_url || "",
          brand_phone: data.brand_phone || "",
          brand_address: data.brand_address || "",
          brand_primary_color: data.brand_primary_color || DEFAULT_PRIMARY,
          brand_accent_color: data.brand_accent_color || DEFAULT_ACCENT,
          ai_assistant_name: data.ai_assistant_name || "",
          widget_avatar_url: isDataUri(data.widget_avatar_url) ? "" : data.widget_avatar_url || "",
          widget_welcome_text: data.widget_welcome_text || "",
          receipt_header: data.receipt_header || "",
          receipt_footer: data.receipt_footer || "",
          tax_id_label: data.tax_id_label || "",
          social_links: {
            website: data.social_links?.website || "",
            instagram: data.social_links?.instagram || "",
            support: data.social_links?.support || "",
          },
        });
      })
      .catch((e) => {
        if (!cancelled) setError(errorText(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [user?.country]);

  const setField = (key, val) => setForm((prev) => ({ ...prev, [key]: val }));
  const setSocial = (key, val) =>
    setForm((prev) => ({
      ...prev,
      social_links: { ...prev.social_links, [key]: val },
    }));

  const handleAssetUpload = async (assetType, file) => {
    if (file.size > 2 * 1024 * 1024) {
      setError("Image file size must be 2 MB or smaller.");
      return;
    }
    const targetField = ASSET_FIELD_MAP[assetType];
    if (!targetField) {
      setError(`Unsupported asset type: ${assetType}`);
      return;
    }
    setUploadingAsset(assetType);
    setOk("");
    setError("");
    try {
      const { data } = await brandingApi.upload(assetType, file);
      const relativeUrl = String(data?.relative_url || "").trim();
      if (!relativeUrl || isDataUri(relativeUrl) || !relativeUrl.startsWith("/")) {
        setError("Upload succeeded but server did not return a valid /media/... URL.");
        return;
      }
      if (data?.branding) {
        setFullEnabled(Boolean(data.branding.full_branding_enabled));
      }
      setForm((prev) => ({
        ...prev,
        [targetField]: relativeUrl,
      }));
      setOk("Image uploaded and saved to your brand profile.");
      refreshUser?.();
    } catch (err) {
      setError(errorText(err, "Image upload failed. Please try again."));
    } finally {
      setUploadingAsset("");
    }
  };

  const handleSave = async (e) => {
    e.preventDefault();
    const candidateUrls = [
      form.brand_logo_url,
      ...(fullEnabled ? [form.brand_favicon_url, form.widget_avatar_url] : []),
    ];
    if (candidateUrls.some(isDataUri)) {
      setOk("");
      setError(BASE64_HINT);
      return;
    }
    setSaving(true);
    setOk("");
    setError("");
    try {
      const payload = {
        brand_display_name: form.brand_display_name,
        brand_logo_url: form.brand_logo_url,
        brand_phone: form.brand_phone,
        brand_address: form.brand_address,
      };
      if (fullEnabled) {
        payload.brand_favicon_url = form.brand_favicon_url;
        payload.brand_primary_color = form.brand_primary_color;
        payload.brand_accent_color = form.brand_accent_color;
        payload.ai_assistant_name = form.ai_assistant_name;
        payload.widget_avatar_url = form.widget_avatar_url;
        payload.widget_welcome_text = form.widget_welcome_text;
        payload.receipt_header = form.receipt_header;
        payload.receipt_footer = form.receipt_footer;
        payload.tax_id_label = form.tax_id_label;
        payload.social_links = form.social_links;
      }
      const { data } = await brandingApi.update(payload);
      setFullEnabled(Boolean(data?.full_branding_enabled));
      if (data?.social_links) {
        setForm((prev) => ({
          ...prev,
          social_links: {
            website: data.social_links.website || "",
            instagram: data.social_links.instagram || "",
            support: data.social_links.support || "",
          },
        }));
      }
      setOk("Branding settings saved cleanly.");
      refreshUser?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <div className="ad-skeleton" style={{ height: 380 }} />;
  }

  const previewPrimary = fullEnabled ? form.brand_primary_color || DEFAULT_PRIMARY : DEFAULT_PRIMARY;
  const previewAccent = fullEnabled ? form.brand_accent_color || DEFAULT_ACCENT : DEFAULT_ACCENT;
  const previewName = form.brand_display_name.trim() || user?.business_name || "Your Business";
  const previewAssistant = fullEnabled && form.ai_assistant_name.trim() ? form.ai_assistant_name.trim() : `${previewName} AI`;
  const previewWelcome =
    fullEnabled && form.widget_welcome_text.trim()
      ? form.widget_welcome_text.trim()
      : "Tap the mic or ask about items, timings, or orders.";
  const previewLogo = resolveMediaUrl(form.brand_logo_url);
  const previewAvatar = resolveMediaUrl((fullEnabled && form.widget_avatar_url.trim()) || form.brand_logo_url.trim());
  const previewFavicon = resolveMediaUrl((fullEnabled && form.brand_favicon_url.trim()) || form.brand_logo_url.trim());
  const sampleAmt = (n) => formatCompanyMoney(n, country);

  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "minmax(0, 1.35fr) minmax(300px, 0.95fr)",
        gap: 18,
        alignItems: "start",
      }}
      className="br-grid"
    >
      <style>{`
        @media (max-width: 980px) {
          .br-grid { grid-template-columns: 1fr !important; }
        }
      `}</style>

      {/* LEFT COLUMN: Form Sections */}
      <form className="se-stack" onSubmit={handleSave}>
        {ok && <div className="se-ok" role="status">{ok}</div>}
        {error && <div className="ad-alert" role="alert">{error}</div>}

        {/* Tier 1: Basic Identity (All Countries) */}
        <div className="se-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 4 }}>
            <h3>Basic Business Identity</h3>
            <span className="se-badge green">Included · All Regions</span>
          </div>
          <p className="se-sub">
            Displayed on your public AI assistant link, embeddable website widget, and 80mm thermal receipts.
          </p>

          <div className="se-two">
            <div className="se-field">
              <label htmlFor="brand_display_name">Brand Display Name</label>
              <input
                id="brand_display_name"
                value={form.brand_display_name}
                onChange={(e) => setField("brand_display_name", e.target.value)}
                placeholder={user?.business_name || "e.g. Bella Bistro London"}
              />
            </div>
            <div className="se-field">
              <label htmlFor="brand_phone">Business Phone</label>
              <input
                id="brand_phone"
                value={form.brand_phone}
                onChange={(e) => setField("brand_phone", e.target.value)}
                placeholder="+44 20 7946 0192"
              />
            </div>
          </div>

          <ImageUploadField
            id="brand_logo_url"
            label="Business Logo"
            assetType="logo"
            value={form.brand_logo_url}
            onChangeUrl={(val) => setField("brand_logo_url", val)}
            onUpload={handleAssetUpload}
            uploading={uploadingAsset === "logo"}
            accept=".png,.jpg,.jpeg,.webp"
            hint="PNG, JPG or WEBP · Max 2 MB · Shown on AI Widget & 80mm Receipts"
            placeholder="https://example.com/logo.png"
          />

          <div className="se-field" style={{ marginBottom: 0 }}>
            <label htmlFor="brand_address">Business Address</label>
            <input
              id="brand_address"
              value={form.brand_address}
              onChange={(e) => setField("brand_address", e.target.value)}
              placeholder="221B Baker Street, London"
            />
          </div>
        </div>

        {/* Tier 2: Full Custom Branding (UK & USA) */}
        <div className="se-card" style={{ opacity: fullEnabled ? 1 : 0.92 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 4, flexWrap: "wrap" }}>
            <h3>Full Custom Branding</h3>
            {fullEnabled ? (
              <span className="se-badge pink">Unlocked · {COUNTRY_NAMES[country] || country}</span>
            ) : (
              <span className="se-badge amber">🔒 UK &amp; USA Plans Only</span>
            )}
          </div>
          <p className="se-sub">
            Customize brand colors, browser tab favicon, AI persona &amp; greeting, thermal receipt header/footer, Tax/VAT ID, and social links.
          </p>

          {!fullEnabled && (
            <div
              style={{
                background: "#fffbeb",
                border: "1px solid #fde68a",
                color: "#92400e",
                borderRadius: 12,
                padding: "11px 14px",
                fontSize: 13,
                marginBottom: 16,
                lineHeight: 1.5,
              }}
            >
              Full Custom Branding is enabled automatically for <strong>United Kingdom (UK)</strong> and{" "}
              <strong>United States (USA)</strong> accounts. Your <strong>Pakistan</strong> plan includes Basic
              Business Identity above; contact Rides AI support if you need an exception override.
            </div>
          )}

          <div className="se-two">
            <div className="se-field">
              <label htmlFor="brand_primary_color">Primary Brand Color</label>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <input
                  type="color"
                  disabled={!fullEnabled}
                  value={/^#[0-9a-fA-F]{6}$/.test(form.brand_primary_color) ? form.brand_primary_color : DEFAULT_PRIMARY}
                  onChange={(e) => setField("brand_primary_color", e.target.value)}
                  style={{ width: 46, padding: 3, cursor: fullEnabled ? "pointer" : "not-allowed" }}
                />
                <input
                  id="brand_primary_color"
                  disabled={!fullEnabled}
                  value={form.brand_primary_color}
                  onChange={(e) => setField("brand_primary_color", e.target.value)}
                  placeholder="#ff77ff"
                  style={{ flex: 1 }}
                />
              </div>
            </div>

            <div className="se-field">
              <label htmlFor="brand_accent_color">Accent Color</label>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <input
                  type="color"
                  disabled={!fullEnabled}
                  value={/^#[0-9a-fA-F]{6}$/.test(form.brand_accent_color) ? form.brand_accent_color : DEFAULT_ACCENT}
                  onChange={(e) => setField("brand_accent_color", e.target.value)}
                  style={{ width: 46, padding: 3, cursor: fullEnabled ? "pointer" : "not-allowed" }}
                />
                <input
                  id="brand_accent_color"
                  disabled={!fullEnabled}
                  value={form.brand_accent_color}
                  onChange={(e) => setField("brand_accent_color", e.target.value)}
                  placeholder="#c026d3"
                  style={{ flex: 1 }}
                />
              </div>
            </div>

            <div className="se-field">
              <label htmlFor="ai_assistant_name">AI Assistant Name</label>
              <input
                id="ai_assistant_name"
                disabled={!fullEnabled}
                value={form.ai_assistant_name}
                onChange={(e) => setField("ai_assistant_name", e.target.value)}
                placeholder="e.g. Aria, Bella Concierge"
              />
            </div>

            <div className="se-field">
              <label htmlFor="tax_id_label">Tax / VAT / EIN Label (Receipts)</label>
              <input
                id="tax_id_label"
                disabled={!fullEnabled}
                value={form.tax_id_label}
                onChange={(e) => setField("tax_id_label", e.target.value)}
                placeholder="e.g. VAT Reg # GB123456789"
              />
            </div>
          </div>

          <ImageUploadField
            id="brand_favicon_url"
            label="Browser Tab Favicon"
            assetType="favicon"
            value={form.brand_favicon_url}
            onChangeUrl={(val) => setField("brand_favicon_url", val)}
            onUpload={handleAssetUpload}
            uploading={uploadingAsset === "favicon"}
            disabled={!fullEnabled}
            accept=".png,.jpg,.jpeg,.webp,.ico"
            hint="PNG, ICO, JPG or WEBP · Max 2 MB · Updates browser tab icon on your public AI page"
            placeholder="https://example.com/favicon.ico"
          />

          <ImageUploadField
            id="widget_avatar_url"
            label="Widget Avatar Image (Optional)"
            assetType="widget_avatar"
            value={form.widget_avatar_url}
            onChangeUrl={(val) => setField("widget_avatar_url", val)}
            onUpload={handleAssetUpload}
            uploading={uploadingAsset === "widget_avatar"}
            disabled={!fullEnabled}
            accept=".png,.jpg,.jpeg,.webp"
            hint="PNG, JPG or WEBP · Max 2 MB · Falls back to Business Logo if empty"
            placeholder="https://example.com/avatar.png"
            square={false}
          />

          <div className="se-field">
            <label htmlFor="widget_welcome_text">AI Widget Welcome Message</label>
            <input
              id="widget_welcome_text"
              disabled={!fullEnabled}
              value={form.widget_welcome_text}
              onChange={(e) => setField("widget_welcome_text", e.target.value)}
              placeholder="Hi! Ask me about today's specials or book a table in seconds."
            />
          </div>

          <div className="se-two">
            <div className="se-field">
              <label htmlFor="receipt_header">Thermal Receipt Header</label>
              <input
                id="receipt_header"
                disabled={!fullEnabled}
                value={form.receipt_header}
                onChange={(e) => setField("receipt_header", e.target.value)}
                placeholder="e.g. Freshly Prepared Daily"
              />
            </div>

            <div className="se-field">
              <label htmlFor="receipt_footer">Thermal Receipt Footer</label>
              <input
                id="receipt_footer"
                disabled={!fullEnabled}
                value={form.receipt_footer}
                onChange={(e) => setField("receipt_footer", e.target.value)}
                placeholder="e.g. Show this receipt for 10% off next visit"
              />
            </div>
          </div>

          <div className="se-two" style={{ marginBottom: 0 }}>
            <div className="se-field">
              <label htmlFor="social_website">Website URL</label>
              <input
                id="social_website"
                disabled={!fullEnabled}
                value={form.social_links.website}
                onChange={(e) => setSocial("website", e.target.value)}
                placeholder="www.yourbusiness.com"
              />
              <small>Entering www.example.com automatically adds https://</small>
            </div>
            <div className="se-field">
              <label htmlFor="social_instagram">Instagram URL</label>
              <input
                id="social_instagram"
                disabled={!fullEnabled}
                value={form.social_links.instagram}
                onChange={(e) => setSocial("instagram", e.target.value)}
                placeholder="instagram.com/yourbusiness"
              />
            </div>
          </div>

          <div className="se-field" style={{ marginBottom: 0 }}>
            <label htmlFor="social_support">Support Contact / Link</label>
            <input
              id="social_support"
              disabled={!fullEnabled}
              value={form.social_links.support}
              onChange={(e) => setSocial("support", e.target.value)}
              placeholder="support@yourbusiness.com"
            />
          </div>
        </div>

        {/* Permanent Attribution Rule */}
        <div className="se-card" style={{ background: "#fdf9fe", borderColor: "#f0abfc" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 14.5 }}>Platform Attribution</h3>
              <p className="se-sub" style={{ margin: "3px 0 0" }}>
                Permanently displayed across all public AI widgets and printed receipts in all regions.
              </p>
            </div>
            <span className="se-badge pink">🔒 {POWERED_BY}</span>
          </div>
        </div>

        <div className="se-actions">
          <button type="submit" className="ad-btn ad-btn-primary" disabled={saving || Boolean(uploadingAsset)}>
            {saving ? "Saving Branding..." : "Save Branding Settings"}
          </button>
        </div>
      </form>

      {/* RIGHT COLUMN: Live Compact Preview Panel */}
      <div className="se-stack" style={{ position: "sticky", top: 18 }}>
        {/* Mini Browser Tab Favicon Preview */}
        <div className="se-card" style={{ padding: "14px 16px" }}>
          <div style={{ fontSize: 11.5, fontWeight: 800, color: "#86198f", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
            Browser Tab Preview
          </div>
          <div
            style={{
              background: "#f1f5f9",
              borderRadius: "10px 10px 0 0",
              padding: "8px 10px 0",
              border: "1px solid #e2e8f0",
              borderBottom: "none",
            }}
          >
            <div
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 8,
                background: "#ffffff",
                borderRadius: "8px 8px 0 0",
                padding: "7px 12px",
                border: "1px solid #e2e8f0",
                borderBottom: "1px solid #ffffff",
                maxWidth: "100%",
              }}
            >
              {previewFavicon ? (
                <img
                  src={previewFavicon}
                  alt="Favicon preview"
                  style={{ width: 16, height: 16, borderRadius: 3, objectFit: "contain", flexShrink: 0 }}
                />
              ) : (
                <span style={{ fontSize: 13 }}>🌐</span>
              )}
              <span
                style={{
                  fontSize: 12,
                  fontWeight: 600,
                  color: "#0f172a",
                  whiteSpace: "nowrap",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                }}
              >
                {previewName} — AI Assistant
              </span>
            </div>
          </div>
        </div>

        {/* Mini AI Widget Preview */}
        <div className="se-card">
          <div style={{ fontSize: 11.5, fontWeight: 800, color: "#86198f", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 10 }}>
            Live AI Widget Preview
          </div>
          <div
            style={{
              border: `1.5px solid ${previewPrimary}`,
              borderRadius: 16,
              overflow: "hidden",
              background: "#fafafa",
              boxShadow: "0 8px 22px rgba(15,23,42,0.06)",
            }}
          >
            <div
              style={{
                background: `linear-gradient(135deg, ${previewPrimary} 0%, ${previewAccent} 100%)`,
                color: "#ffffff",
                padding: "11px 14px",
                display: "flex",
                alignItems: "center",
                gap: 10,
              }}
            >
              {previewAvatar || previewLogo ? (
                <img
                  src={previewAvatar || previewLogo}
                  alt={previewName}
                  style={{ width: 32, height: 32, borderRadius: "50%", objectFit: "cover", background: "#fff" }}
                />
              ) : (
                <div
                  style={{
                    width: 32,
                    height: 32,
                    borderRadius: "50%",
                    background: "rgba(255,255,255,0.22)",
                    display: "grid",
                    placeItems: "center",
                    fontSize: 14,
                  }}
                >
                  🎤
                </div>
              )}
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 800, fontSize: 13.5, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                  {previewName}
                </div>
                <div style={{ fontSize: 11, opacity: 0.92 }}>{previewAssistant} · Live Voice AI</div>
              </div>
            </div>

            <div style={{ padding: 14, display: "grid", gap: 10, background: "#ffffff" }}>
              <div
                style={{
                  background: "#f8fafc",
                  border: "1px solid #e2e8f0",
                  borderRadius: 12,
                  padding: "10px 12px",
                  fontSize: 12.5,
                  color: "#334155",
                  lineHeight: 1.45,
                }}
              >
                {previewWelcome}
              </div>

              <div style={{ display: "flex", justifyContent: "center", padding: "4px 0" }}>
                <div
                  style={{
                    width: 46,
                    height: 46,
                    borderRadius: "50%",
                    background: `linear-gradient(135deg, ${previewPrimary} 0%, ${previewAccent} 100%)`,
                    color: "#fff",
                    display: "grid",
                    placeItems: "center",
                    fontSize: 20,
                    boxShadow: "0 6px 16px rgba(15,23,42,0.16)",
                  }}
                >
                  🎙️
                </div>
              </div>
            </div>

            <div
              style={{
                borderTop: "1px solid #f1f5f9",
                background: "#ffffff",
                padding: "7px 10px",
                textAlign: "center",
                fontSize: 10.5,
                fontWeight: 700,
                color: "#64748b",
              }}
            >
              {POWERED_BY}
            </div>
          </div>
        </div>

        {/* Mini 80mm Receipt Preview */}
        <div className="se-card">
          <div style={{ fontSize: 11.5, fontWeight: 800, color: "#86198f", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 10 }}>
            Live 80mm Receipt Preview
          </div>
          <div
            style={{
              background: "#ffffff",
              border: "1px dashed #cbd5e1",
              borderRadius: 10,
              padding: "14px 14px 12px",
              fontFamily: "'Courier New', Courier, monospace",
              fontSize: 11.5,
              color: "#0f172a",
            }}
          >
            <div style={{ textAlign: "center" }}>
              {previewLogo && (
                <img
                  src={previewLogo}
                  alt={previewName}
                  style={{ maxHeight: 36, maxWidth: 115, objectFit: "contain", marginBottom: 4 }}
                />
              )}
              <div style={{ fontWeight: 800, fontSize: 13.5, textTransform: "uppercase" }}>{previewName}</div>
              {form.brand_address.trim() && <div>{form.brand_address.trim()}</div>}
              {form.brand_phone.trim() && <div>Tel: {form.brand_phone.trim()}</div>}
              {fullEnabled && form.tax_id_label.trim() && <div>{form.tax_id_label.trim()}</div>}
              {fullEnabled && form.receipt_header.trim() && <div>{form.receipt_header.trim()}</div>}
            </div>

            <div style={{ borderTop: "1px dashed #94a3b8", margin: "8px 0" }} />
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>2x Signature Combo</span>
              <span>{sampleAmt(24)}</span>
            </div>
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>Delivery Fee</span>
              <span>{sampleAmt(4)}</span>
            </div>
            <div style={{ borderTop: "1px double #64748b", margin: "6px 0" }} />
            <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 800, fontSize: 12.5 }}>
              <span>TOTAL</span>
              <span>{sampleAmt(28)}</span>
            </div>
            <div style={{ borderTop: "1px dashed #94a3b8", margin: "8px 0" }} />

            <div style={{ textAlign: "center", fontSize: 10.5, color: "#475569" }}>
              {fullEnabled && form.receipt_footer.trim()
                ? form.receipt_footer.trim()
                : "Thank you for your order!"}
              <div style={{ marginTop: 4, fontWeight: 700, color: "#0f172a" }}>{POWERED_BY}</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
