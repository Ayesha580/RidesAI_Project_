import axiosClient, { API } from "./axiosClient";

const API_ORIGIN = API.replace(/\/api\/?$/, "");

export function resolveMediaUrl(url) {
  const raw = String(url || "").trim();
  if (!raw || /^data:/i.test(raw)) return "";
  if (raw.startsWith("/")) return `${API_ORIGIN}${raw}`;
  if (raw.startsWith("media/")) return `${API_ORIGIN}/${raw}`;
  return raw;
}

export const brandingApi = {
  get: (companyId) =>
    axiosClient.get("/companies/branding/", {
      params: companyId ? { company_id: companyId } : undefined,
    }),
  update: (payload, companyId) =>
    axiosClient.patch("/companies/branding/", payload, {
      params: companyId ? { company_id: companyId } : undefined,
    }),
  upload: (assetType, file, companyId) => {
    const formData = new FormData();
    formData.append("asset_type", assetType);
    formData.append("file", file);
    return axiosClient.post("/companies/branding/upload/", formData, {
      params: companyId ? { company_id: companyId } : undefined,
    });
  },
};
