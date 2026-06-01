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

export function health() {
  return request("/health");
}

export function listAiPdfJobs() {
  return request("/api/ai-pdf/jobs");
}

export function createAiPdfJob(formData) {
  return request("/api/ai-pdf/jobs", { method: "POST", body: formData });
}

export function getAiPdfJob(jobId) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}`);
}

export function getAiPdfStatus(jobId) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/status`);
}

export function getAiPdfSourcePreviewUrl(jobId) {
  return `${API_BASE_URL}/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/source/preview`;
}

export function getAiPdfTopicPreviewUrl(jobId, topicNum) {
  return `${API_BASE_URL}/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/topics/${encodeURIComponent(topicNum)}/preview`;
}

export function extractAiPdfTopics(jobId) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/extract/topics`, { method: "POST" });
}

export async function getAiPdfTopics(jobId) {
  const raw = await request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/topics`);
  return {
    ...raw,
    topics: Array.isArray(raw?.topics) ? raw.topics : [],
    approved: Boolean(raw?.approved || raw?.approved_all),
  };
}

export function saveAiPdfTopics(jobId, topics) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/topics`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topics }),
  });
}

export function approveAiPdfTopics(jobId, topics) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/topics/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topics }),
  });
}

export function extractAiPdfLessons(jobId) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/extract/lessons`, { method: "POST" });
}

export async function getAiPdfLessons(jobId) {
  const raw = await request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/lessons`);
  return {
    ...raw,
    lessons: Array.isArray(raw?.lessons) ? raw.lessons : [],
    approved: Boolean(raw?.approved || raw?.approved_all),
  };
}

export function saveAiPdfLessons(jobId, lessons) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/lessons`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lessons }),
  });
}

export function approveAiPdfLessons(jobId, lessons) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/lessons/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lessons }),
  });
}

export function extractAiPdfChunks(jobId) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/extract/chunks`, { method: "POST" });
}

export async function getAiPdfChunks(jobId) {
  const raw = await request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/chunks`);
  return {
    ...raw,
    chunks: Array.isArray(raw?.chunks) ? raw.chunks : [],
    approved: Boolean(raw?.approved || raw?.approved_all),
  };
}

export function saveAiPdfChunks(jobId, chunks) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/chunks`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chunks }),
  });
}

export function approveAiPdfChunks(jobId, chunks) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/chunks/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chunks }),
  });
}

export function importAiPdfPostgres(jobId) {
  return request(`/api/ai-pdf/jobs/${encodeURIComponent(jobId)}/import-postgres`, { method: "POST" });
}

export function normalizeMinioUrl(url) {
  if (!url) return null;
  try {
    const u = new URL(url);
    if (u.hostname === "minio" || u.hostname === "edu_minio") {
      u.hostname = "localhost";
      return u.toString();
    }
    return url;
  } catch (err) {
    if (typeof url === "string") {
      if (url.includes("http://minio:9000")) return url.replace("http://minio:9000", "http://localhost:9000");
      if (url.includes("http://edu_minio:9000")) return url.replace("http://edu_minio:9000", "http://localhost:9000");
      return url;
    }
    return null;
  }
}

export function getPdfUrl(item) {
  if (!item || typeof item !== "object") return null;
  // Prefer backend file API when canonical id exists (stable endpoint)
  if (item.id) return `${API_BASE_URL}/api/files/${encodeURIComponent(item.id)}`;
  const candidates = [
    item.minio_url,
    item.lesson_minio_url,
    item.chunk_minio_url,
    item.topic_minio_url,
    item.postprocessed_minio_url,
  ];
  for (const c of candidates) {
    if (c) return normalizeMinioUrl(c);
  }
  return null;
}

export function getDownloadUrl(item) {
  if (!item || typeof item !== "object") return null;
  if (item.id) return `${API_BASE_URL}/api/files/${encodeURIComponent(item.id)}?download=true`;
  const candidates = [item.minio_url, item.lesson_minio_url, item.chunk_minio_url, item.topic_minio_url, item.postprocessed_minio_url];
  for (const c of candidates) {
    if (c) return normalizeMinioUrl(c);
  }
  return null;
}
