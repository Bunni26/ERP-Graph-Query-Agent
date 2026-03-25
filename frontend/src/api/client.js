import axios from "axios";

const BASE_URL = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");

const api = axios.create({ baseURL: BASE_URL, timeout: 30000 });

export const sendNLQuery = (user_query, session_id = "default") =>
  api.post("/api/query/nl", { user_query, session_id }).then((r) => r.data);

export const getFullGraph = (params = {}) => api.get("/api/graph/full", { params }).then((r) => r.data);

export const getEntitySubgraph = (entity_type, entity_id) =>
  api.get(`/api/graph/entity/${entity_type}/${entity_id}`).then((r) => r.data);

export const clearSession = (session_id) =>
  api.delete(`/api/query/session/${session_id}`).then((r) => r.data);

export default api;
