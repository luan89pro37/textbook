export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, options);
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { raw: text };
    }
  }
  if (!response.ok) {
    const detail = data?.detail || data?.message || response.statusText;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

export function searchEntities({ query, category = "all", tag, page = 1, size = 20 }) {
  const params = new URLSearchParams();
  params.set("q", query);
  if (category) params.set("category", category);
  if (tag) params.set("tag", tag);
  params.set("page", String(page));
  params.set("size", String(size));
  return request(`/api/search?${params.toString()}`);
}
