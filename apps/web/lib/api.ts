import { ApiClient } from "@pineflow/api-client";
import { getToken } from "./auth";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const api = new ApiClient({
  baseUrl: API_URL,
  getToken,
  onUnauthenticated: () => window.dispatchEvent(new Event("pineflow:signed-out")),
});
