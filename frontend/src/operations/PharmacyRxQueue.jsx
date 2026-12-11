import { useCallback, useEffect, useState } from "react";
import OwnerLayout from "../owner/components/OwnerLayout";
import StaffLayout from "../staff/components/StaffLayout";
import { useAuth } from "../context/AuthContext";
import { formatCompanyMoney } from "../constants/currency";
import { pharmacyApi } from "../api/operationsApi";

const ACCENT = "#ff77ff";

const TABS = [
  { key: "pending", label: "Pending Review" },
  { key: "approved", label: "Approved" },
  { key: "rejected", label: "Rejected" },
  { key: "all", label: "All Rx" },
];

const STATUS_STYLE = {
  pending: { bg: "#fef3c7", color: "#92400e", label: "Pending Review" },
  approved: { bg: "#dcfce7", color: "#166534", label: "Approved" },
  rejected: { bg: "#fee2e2", color: "#991b1b", label: "Rejected" },
};

export default function PharmacyRxQueue({ staff = false }) {
  const Layout = staff ? StaffLayout : OwnerLayout;
  const { user } = useAuth();
  const formatMoney = (v) => formatCompanyMoney(v, user?.country);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState("pending");
  const [notesMap, setNotesMap] = useState({});
  const [busyId, setBusyId] = useState(null);
  const [previewImg, setPreviewImg] = useState(null);

  // Manual Upload Rx Modal
  const [showUpload, setShowUpload] = useState(false);
  const [uploadForm, setUploadForm] = useState({
    customer_name: "",
    customer_phone: "",
    doctor_name: "",
    image_url: "",
  });
  const [savingUpload, setSavingUpload] = useState(false);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = activeTab === "all" ? {} : { status: activeTab };
      const res = await pharmacyApi.listRxQueue(params);
      setItems(res.data?.results || []);
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to load Rx verification queue.");
    } finally {
      setLoading(false);
    }
  }, [activeTab]);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  const handleReview = async (rxId, action) => {
    setBusyId(rxId);
    setError("");
    try {
      await pharmacyApi.reviewRx(rxId, {
        action,
        review_notes: notesMap[rxId] || "",
      });
      await loadQueue();
    } catch (err) {
      setError(err?.response?.data?.detail || `Failed to ${action} prescription.`);
    } finally {
      setBusyId(null);
    }
  };

  const handleUploadSubmit = async (e) => {
    e.preventDefault();
    if (!uploadForm.customer_name.trim()) return;
    setSavingUpload(true);
    try {
      await pharmacyApi.uploadRx(uploadForm);
      setShowUpload(false);
      setUploadForm({ customer_name: "", customer_phone: "", doctor_name: "", image_url: "" });
      setActiveTab("pending");
      await loadQueue();
    } catch (err) {
      setError(err?.response?.data?.detail || "Failed to upload prescription.");
    } finally {
      setSavingUpload(false);
    }
  };

  return (
    <Layout title="Rx Verification Queue">
      <div style={{ maxWidth: 1200, margin: "0 auto", padding: "8px 4px 32px" }}>
        {/* Header */}
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
            marginBottom: 20,
          }}
        >
          <div>
            <h1 style={{ margin: 0, fontSize: 22, fontWeight: 700, color: "#111827" }}>
              Rx Verification Queue
            </h1>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "#6b7280" }}>
              Review customer prescriptions before releasing Rx-required orders &amp; deducting FIFO batch stock.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowUpload(true)}
            style={{
              background: ACCENT,
              color: "#111827",
              border: "none",
              borderRadius: 10,
              padding: "10px 18px",
              fontWeight: 700,
              fontSize: 14,
              cursor: "pointer",
            }}
          >
            + Upload Rx
          </button>
        </div>

        {/* Tabs */}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 18 }}>
          {TABS.map((t) => {
            const active = activeTab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setActiveTab(t.key)}
                style={{
                  padding: "7px 14px",
                  borderRadius: 999,
                  border: active ? `1px solid ${ACCENT}` : "1px solid #e5e7eb",
                  background: active ? "rgba(255,119,255,0.16)" : "#fff",
                  color: "#111827",
                  fontWeight: active ? 700 : 500,
                  fontSize: 13,
                  cursor: "pointer",
                }}
              >
                {t.label}
              </button>
            );
          })}
        </div>

        {error && (
          <div
            style={{
              background: "#fef2f2",
              border: "1px solid #fecaca",
              color: "#991b1b",
              padding: "10px 14px",
              borderRadius: 10,
              marginBottom: 14,
              fontSize: 13,
            }}
          >
            {error}
          </div>
        )}

        {loading ? (
          <div style={{ padding: 48, textAlign: "center", color: "#6b7280" }}>
            Loading prescription queue...
          </div>
        ) : items.length === 0 ? (
          <div
            style={{
              background: "#fff",
              border: "1px solid #e5e7eb",
              borderRadius: 14,
              padding: 48,
              textAlign: "center",
              color: "#6b7280",
            }}
          >
            No prescriptions in this queue.
          </div>
        ) : (
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fill, minmax(360px, 1fr))",
              gap: 16,
            }}
          >
            {items.map((rx) => {
              const badge = STATUS_STYLE[rx.status] || STATUS_STYLE.pending;
              const isPending = rx.status === "pending";
              const isBusy = busyId === rx.id;
              return (
                <div
                  key={rx.id}
                  style={{
                    background: "#fff",
                    border: "1px solid #e5e7eb",
                    borderRadius: 14,
                    overflow: "hidden",
                    display: "flex",
                    flexDirection: "column",
                  }}
                >
                  {/* Prescription Image Preview */}
                  <div
                    onClick={() => rx.image_url && setPreviewImg(rx.image_url)}
                    style={{
                      height: 170,
                      background: "#f9fafb",
                      borderBottom: "1px solid #e5e7eb",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      cursor: rx.image_url ? "pointer" : "default",
                      overflow: "hidden",
                    }}
                  >
                    {rx.image_url ? (
                      <img
                        src={rx.image_url}
                        alt="Prescription"
                        style={{ width: "100%", height: "100%", objectFit: "cover" }}
                      />
                    ) : (
                      <div style={{ fontSize: 12, color: "#9ca3af" }}>
                        No prescription image attached
                      </div>
                    )}
                  </div>

                  {/* Card Body */}
                  <div style={{ padding: 16, flex: 1, display: "flex", flexDirection: "column", gap: 10 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                      <div>
                        <div style={{ fontWeight: 700, fontSize: 15, color: "#111827" }}>
                          {rx.customer_name}
                        </div>
                        <div style={{ fontSize: 12, color: "#6b7280" }}>
                          {rx.customer_phone || "—"}
                          {rx.doctor_name ? ` · ${rx.doctor_name}` : ""}
                        </div>
                      </div>
                      <span
                        style={{
                          padding: "4px 10px",
                          borderRadius: 999,
                          fontSize: 11,
                          fontWeight: 700,
                          background: badge.bg,
                          color: badge.color,
                        }}
                      >
                        {badge.label}
                      </span>
                    </div>

                    {rx.order_number && (
                      <div
                        style={{
                          background: "#f9fafb",
                          border: "1px solid #f3f4f6",
                          borderRadius: 10,
                          padding: 10,
                          fontSize: 12,
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
                          <strong>Linked Order: {rx.order_number}</strong>
                          <strong>{formatMoney(rx.order_total)}</strong>
                        </div>
                        {(rx.order_items || []).map((it, idx) => (
                          <div key={idx} style={{ color: "#374151", marginBottom: 2 }}>
                            {it.quantity}× {it.medicine_name}{" "}
                            {it.requires_prescription && (
                              <span
                                style={{
                                  background: "#fef3c7",
                                  color: "#92400e",
                                  fontSize: 10,
                                  fontWeight: 700,
                                  padding: "1px 5px",
                                  borderRadius: 4,
                                }}
                              >
                                Rx
                              </span>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                    {isPending ? (
                      <>
                        <input
                          type="text"
                          value={notesMap[rx.id] || ""}
                          onChange={(e) =>
                            setNotesMap((prev) => ({ ...prev, [rx.id]: e.target.value }))
                          }
                          placeholder="Pharmacist verification notes / rejection reason..."
                          style={{
                            width: "100%",
                            padding: "8px 10px",
                            borderRadius: 8,
                            border: "1px solid #d1d5db",
                            fontSize: 12,
                            boxSizing: "border-box",
                          }}
                        />
                        <div style={{ display: "flex", gap: 8, marginTop: "auto" }}>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleReview(rx.id, "approve")}
                            style={{
                              flex: 1,
                              background: "#16a34a",
                              color: "#fff",
                              border: "none",
                              borderRadius: 9,
                              padding: "9px 12px",
                              fontWeight: 700,
                              fontSize: 12,
                              cursor: "pointer",
                            }}
                          >
                            Approve &amp; Deduct Stock
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleReview(rx.id, "reject")}
                            style={{
                              background: "#fee2e2",
                              color: "#991b1b",
                              border: "none",
                              borderRadius: 9,
                              padding: "9px 14px",
                              fontWeight: 700,
                              fontSize: 12,
                              cursor: "pointer",
                            }}
                          >
                            Reject
                          </button>
                        </div>
                      </>
                    ) : (
                      <div style={{ fontSize: 12, color: "#4b5563", marginTop: "auto" }}>
                        {rx.reviewed_by_name && (
                          <div>
                            <strong>Reviewed by:</strong> {rx.reviewed_by_name}
                          </div>
                        )}
                        {rx.review_notes && (
                          <div style={{ marginTop: 2 }}>
                            <strong>Notes:</strong> {rx.review_notes}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Lightbox */}
      {previewImg && (
        <div
          onClick={() => setPreviewImg(null)}
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(0,0,0,0.7)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1100,
            padding: 20,
          }}
        >
          <img
            src={previewImg}
            alt="Prescription Full Preview"
            style={{ maxWidth: "90vw", maxHeight: "88vh", borderRadius: 12, background: "#fff" }}
          />
        </div>
      )}

      {/* Upload Rx Modal */}
      {showUpload && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(17,24,39,0.45)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1000,
            padding: 16,
          }}
        >
          <div style={{ background: "#fff", borderRadius: 16, padding: 22, width: "100%", maxWidth: 440 }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 14 }}>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>Upload Prescription</h2>
              <button
                type="button"
                onClick={() => setShowUpload(false)}
                style={{ background: "#f3f4f6", border: "none", borderRadius: 8, width: 28, height: 28, cursor: "pointer" }}
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleUploadSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <input
                required
                placeholder="Customer Full Name"
                value={uploadForm.customer_name}
                onChange={(e) => setUploadForm((p) => ({ ...p, customer_name: e.target.value }))}
                style={inputStyle}
              />
              <input
                placeholder="Customer Phone (+92300...)"
                value={uploadForm.customer_phone}
                onChange={(e) => setUploadForm((p) => ({ ...p, customer_phone: e.target.value }))}
                style={inputStyle}
              />
              <input
                placeholder="Prescribing Doctor Name"
                value={uploadForm.doctor_name}
                onChange={(e) => setUploadForm((p) => ({ ...p, doctor_name: e.target.value }))}
                style={inputStyle}
              />
              <input
                placeholder="Prescription Image URL"
                value={uploadForm.image_url}
                onChange={(e) => setUploadForm((p) => ({ ...p, image_url: e.target.value }))}
                style={inputStyle}
              />
              <button
                type="submit"
                disabled={savingUpload}
                style={{
                  marginTop: 6,
                  background: ACCENT,
                  color: "#111827",
                  border: "none",
                  borderRadius: 10,
                  padding: "10px 16px",
                  fontWeight: 700,
                  cursor: "pointer",
                }}
              >
                {savingUpload ? "Uploading..." : "Add to Rx Queue"}
              </button>
            </form>
          </div>
        </div>
      )}
    </Layout>
  );
}

const inputStyle = {
  width: "100%",
  padding: "9px 12px",
  borderRadius: 8,
  border: "1px solid #d1d5db",
  fontSize: 13,
  boxSizing: "border-box",
};
