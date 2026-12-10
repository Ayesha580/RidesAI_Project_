import axiosClient from "./axiosClient";

export async function listDispatchTickets(params = {}) {
  const { data } = await axiosClient.get("/operations/dispatch/", { params });
  return {
    results: data?.results || [],
    counts: data?.counts || {
      pending: 0,
      preparing: 0,
      ready_for_pickup: 0,
      collected: 0,
      collected_today: 0,
      cancelled: 0,
      urgent: 0,
      total: 0,
    },
  };
}

export async function createDispatchTicket(payload) {
  const { data } = await axiosClient.post("/operations/dispatch/", payload);
  return data;
}

export async function updateDispatchTicket(id, payload) {
  const { data } = await axiosClient.patch(`/operations/dispatch/${id}/`, payload);
  return data;
}

export async function advanceDispatchTicket(id, payload = {}) {
  const { data } = await axiosClient.post(`/operations/dispatch/${id}/advance/`, payload);
  return data;
}

export async function deleteDispatchTicket(id) {
  await axiosClient.delete(`/operations/dispatch/${id}/`);
}

export async function getDispatchSummary(params = {}) {
  const { data } = await axiosClient.get("/operations/dispatch/summary/", { params });
  return data;
}
