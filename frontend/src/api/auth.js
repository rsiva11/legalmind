import { apiRequest, setToken } from "./client";

export async function loginUser({ email, password }) {
  const data = await apiRequest("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  return data;
}

export async function registerUser({ email, full_name, password }) {
  const data = await apiRequest("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, full_name, password }),
  });
  return data;
}

export function fetchCurrentUser() {
  return apiRequest("/api/v1/auth/me");
}

export function logoutUser() {
  setToken(null);
}