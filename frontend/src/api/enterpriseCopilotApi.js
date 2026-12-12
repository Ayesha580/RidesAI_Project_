import axiosClient from "./axiosClient";

export const enterpriseCopilotApi = {
  listDocuments: async (params = {}) => {
    const { data } = await axiosClient.get("/enterprise-copilot/documents/", { params });
    return data;
  },
  uploadDocument: async ({ file, title, category }) => {
    const formData = new FormData();
    formData.append("file", file);
    if (title) formData.append("title", title);
    if (category) formData.append("category", category);
    const { data } = await axiosClient.post("/enterprise-copilot/documents/", formData);
    return data;
  },
  deleteDocument: async (docId) => {
    const { data } = await axiosClient.delete(`/enterprise-copilot/documents/${docId}/`);
    return data;
  },
  listSessions: async () => {
    const { data } = await axiosClient.get("/enterprise-copilot/sessions/");
    return data;
  },
  getSession: async (sessionId) => {
    const { data } = await axiosClient.get(`/enterprise-copilot/sessions/${sessionId}/`);
    return data;
  },
  deleteSession: async (sessionId) => {
    const { data } = await axiosClient.delete(`/enterprise-copilot/sessions/${sessionId}/`);
    return data;
  },
  runResearch: async ({ query, session_id, auto_execute = false }) => {
    const payload = { query, auto_execute: Boolean(auto_execute) };
    if (session_id) payload.session_id = session_id;
    const { data } = await axiosClient.post("/enterprise-copilot/research/", payload);
    return data;
  },
  getMetricsSnapshot: async () => {
    const { data } = await axiosClient.get("/enterprise-copilot/suggestions/");
    return data;
  },
  runStrategicAnalysis: async () => {
    const { data } = await axiosClient.post("/enterprise-copilot/suggestions/", {});
    return data;
  },
  listActions: async (params = {}) => {
    const { data } = await axiosClient.get("/enterprise-copilot/actions/", { params });
    return data;
  },
  executeAction: async (actionId) => {
    const { data } = await axiosClient.post(`/enterprise-copilot/actions/${actionId}/execute/`, {});
    return data;
  },
  rejectAction: async (actionId, reason = "") => {
    const { data } = await axiosClient.post(`/enterprise-copilot/actions/${actionId}/reject/`, { reason });
    return data;
  },
};
