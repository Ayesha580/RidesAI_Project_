import axiosClient, { API } from "./axiosClient";

export function getLocalTestReceiverUrl() {
  return `${API}/operations/integrations/test-receiver/`;
}

export async function getAppsScriptGuide() {
  const { data } = await axiosClient.get("/operations/integrations/sheets/script/");
  return data;
}

export async function listGoogleSheets() {
  const { data } = await axiosClient.get("/operations/integrations/sheets/");
  return data?.results || [];
}

export async function createGoogleSheet(payload) {
  const { data } = await axiosClient.post("/operations/integrations/sheets/", payload);
  return data;
}

export async function updateGoogleSheet(id, payload) {
  const { data } = await axiosClient.patch(`/operations/integrations/sheets/${id}/`, payload);
  return data;
}

export async function deleteGoogleSheet(id) {
  await axiosClient.delete(`/operations/integrations/sheets/${id}/`);
}

export async function testGoogleSheet(id) {
  const { data } = await axiosClient.post(`/operations/integrations/sheets/${id}/test/`);
  return data;
}

export async function listWebhooks() {
  const { data } = await axiosClient.get("/operations/integrations/webhooks/");
  return data?.results || [];
}

export async function createWebhook(payload) {
  const { data } = await axiosClient.post("/operations/integrations/webhooks/", payload);
  return data;
}

export async function updateWebhook(id, payload) {
  const { data } = await axiosClient.patch(`/operations/integrations/webhooks/${id}/`, payload);
  return data;
}

export async function deleteWebhook(id) {
  await axiosClient.delete(`/operations/integrations/webhooks/${id}/`);
}

export async function testWebhook(id) {
  const { data } = await axiosClient.post(`/operations/integrations/webhooks/${id}/test/`);
  return data;
}

export async function listIntegrationLogs(params = {}) {
  const { data } = await axiosClient.get("/operations/integrations/logs/", { params });
  return data?.results || [];
}

export async function retryIntegrationLog(id) {
  const { data } = await axiosClient.post(`/operations/integrations/logs/${id}/retry/`);
  return data;
}
