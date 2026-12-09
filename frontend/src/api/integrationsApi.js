import axiosClient, { API } from "./axiosClient";

function companyParams(companyId, extra = {}) {
  const params = { ...extra };
  if (companyId) params.company_id = companyId;
  return params;
}

export function getLocalTestReceiverUrl() {
  return `${API}/operations/integrations/test-receiver/`;
}

export async function getAppsScriptGuide() {
  const { data } = await axiosClient.get("/operations/integrations/sheets/script/");
  return data;
}

export async function listGoogleSheets(companyId = null) {
  const { data } = await axiosClient.get("/operations/integrations/sheets/", {
    params: companyParams(companyId),
  });
  return data?.results || [];
}

export async function createGoogleSheet(payload, companyId = null) {
  const body = companyId ? { ...payload, company_id: companyId } : payload;
  const { data } = await axiosClient.post("/operations/integrations/sheets/", body, {
    params: companyParams(companyId),
  });
  return data;
}

export async function updateGoogleSheet(id, payload, companyId = null) {
  const body = companyId ? { ...payload, company_id: companyId } : payload;
  const { data } = await axiosClient.patch(`/operations/integrations/sheets/${id}/`, body, {
    params: companyParams(companyId),
  });
  return data;
}

export async function deleteGoogleSheet(id, companyId = null) {
  await axiosClient.delete(`/operations/integrations/sheets/${id}/`, {
    params: companyParams(companyId),
  });
}

export async function testGoogleSheet(id, companyId = null) {
  const { data } = await axiosClient.post(
    `/operations/integrations/sheets/${id}/test/`,
    companyId ? { company_id: companyId } : {},
    { params: companyParams(companyId) }
  );
  return data;
}

export async function listWebhooks(companyId = null) {
  const { data } = await axiosClient.get("/operations/integrations/webhooks/", {
    params: companyParams(companyId),
  });
  return data?.results || [];
}

export async function createWebhook(payload, companyId = null) {
  const body = companyId ? { ...payload, company_id: companyId } : payload;
  const { data } = await axiosClient.post("/operations/integrations/webhooks/", body, {
    params: companyParams(companyId),
  });
  return data;
}

export async function updateWebhook(id, payload, companyId = null) {
  const body = companyId ? { ...payload, company_id: companyId } : payload;
  const { data } = await axiosClient.patch(`/operations/integrations/webhooks/${id}/`, body, {
    params: companyParams(companyId),
  });
  return data;
}

export async function deleteWebhook(id, companyId = null) {
  await axiosClient.delete(`/operations/integrations/webhooks/${id}/`, {
    params: companyParams(companyId),
  });
}

export async function testWebhook(id, companyId = null) {
  const { data } = await axiosClient.post(
    `/operations/integrations/webhooks/${id}/test/`,
    companyId ? { company_id: companyId } : {},
    { params: companyParams(companyId) }
  );
  return data;
}

export async function listIntegrationLogs(params = {}, companyId = null) {
  const { data } = await axiosClient.get("/operations/integrations/logs/", {
    params: companyParams(companyId, params),
  });
  return data?.results || [];
}

export async function retryIntegrationLog(id, companyId = null) {
  const { data } = await axiosClient.post(
    `/operations/integrations/logs/${id}/retry/`,
    companyId ? { company_id: companyId } : {},
    { params: companyParams(companyId) }
  );
  return data;
}
