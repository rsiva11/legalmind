import { apiRequest, setToken } from "./client.js";

export async function loginUser({ email, password }) {
  const data = await apiRequest("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  return data;
}

export function fetchCurrentUser() {
  return apiRequest("/api/v1/auth/me");
}

export function logoutUser() {
  setToken(null);
}