// Thin fetch wrapper around the FastAPI backend.
const BASE = import.meta.env.VITE_API_URL ?? "";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, { method = "GET", body } = {}) {
  let res;
  try {
    res = await fetch(`${BASE}/api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Cannot reach the API. Is the backend running on :8000?", 0);
  }
  if (!res.ok) {
    let message = res.statusText;
    try {
      const j = await res.json();
      message =
        j.error?.message ||
        (Array.isArray(j.detail) ? j.detail.map((d) => d.msg.replace(/^Value error, /, "")).join("; ") : j.detail) ||
        message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(message, res.status);
  }
  return res.status === 204 ? null : res.json();
}

export const api = {
  health: () => request("/health"),
  stats: () => request("/stats"),
  listReviews: () => request("/reviews"),
  getReview: (id) => request(`/reviews/${id}`),
  createReview: (payload) => request("/reviews", { method: "POST", body: payload }),
  deleteReview: (id) => request(`/reviews/${id}`, { method: "DELETE" }),
  setFeedback: (id, index, vote) =>
    request(`/reviews/${id}/findings/${index}/feedback`, { method: "PUT", body: { vote } }),
  listRepos: () => request("/repos"),
  indexRepo: (repo, ref) => request("/repos/index", { method: "POST", body: { repo, ref: ref || null } }),
  deleteRepo: (repo) => request(`/repos/${repo}`, { method: "DELETE" }),
};
