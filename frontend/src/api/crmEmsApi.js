import axiosClient, { API } from "./axiosClient";

export async function getModulesToggle() {
  const { data } = await axiosClient.get("/operations/modules/");
  return data;
}

export async function updateModulesToggle(payload) {
  const { data } = await axiosClient.patch("/operations/modules/", payload);
  return data;
}

export async function getCRMSummary() {
  const { data } = await axiosClient.get("/operations/crm/summary/");
  return data;
}

export async function listCRMProfiles(params = {}) {
  const { data } = await axiosClient.get("/operations/crm/profiles/", { params });
  return data?.results || [];
}

export async function upsertCRMProfile(payload) {
  const { data } = await axiosClient.post("/operations/crm/profiles/", payload);
  return data;
}

export async function updateCRMProfile(id, payload) {
  const numericId = id === null || id === undefined || id === "" || id === "null" ? NaN : Number(id);
  if (!Number.isFinite(numericId) || numericId <= 0) {
    return upsertCRMProfile(payload);
  }
  const { data } = await axiosClient.patch(`/operations/crm/profiles/${numericId}/`, payload);
  return data;
}

export async function deleteCRMProfile(id) {
  await axiosClient.delete(`/operations/crm/profiles/${id}/`);
}

export async function listCRMFollowUps(params = {}) {
  const { data } = await axiosClient.get("/operations/crm/followups/", { params });
  return data?.results || [];
}

export async function createCRMFollowUp(payload) {
  const { data } = await axiosClient.post("/operations/crm/followups/", payload);
  return data;
}

export async function completeCRMFollowUp(id) {
  const { data } = await axiosClient.post(`/operations/crm/followups/${id}/complete/`);
  return data;
}

export async function deleteCRMFollowUp(id) {
  await axiosClient.delete(`/operations/crm/followups/${id}/`);
}

export async function listEMSShifts(params = {}) {
  const { data } = await axiosClient.get("/operations/ems/shifts/", { params });
  return data?.results || [];
}

export async function createEMSShift(payload) {
  const { data } = await axiosClient.post("/operations/ems/shifts/", payload);
  return data;
}

export async function checkInEMSShift(id) {
  const { data } = await axiosClient.post(`/operations/ems/shifts/${id}/check-in/`);
  return data;
}

export async function checkOutEMSShift(id) {
  const { data } = await axiosClient.post(`/operations/ems/shifts/${id}/check-out/`);
  return data;
}

export async function deleteEMSShift(id) {
  await axiosClient.delete(`/operations/ems/shifts/${id}/`);
}

export async function getEMSAnalytics() {
  const { data } = await axiosClient.get("/operations/ems/analytics/");
  return data;
}

export async function listSuperAdminApiKeys(companyId) {
  const { data } = await axiosClient.get("/operations/superadmin/api-keys/", {
    params: { company_id: companyId },
  });
  return data?.results || [];
}

export async function createSuperAdminApiKey(companyId, payload) {
  const { data } = await axiosClient.post("/operations/superadmin/api-keys/", {
    company_id: companyId,
    ...payload,
  });
  return data;
}

export async function revokeSuperAdminApiKey(keyId) {
  const { data } = await axiosClient.post(`/operations/superadmin/api-keys/${keyId}/revoke/`);
  return data;
}

export function getExternalApiBaseUrl() {
  return `${API}/v1/external`;
}
