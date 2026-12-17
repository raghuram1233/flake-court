// Empty = same origin (local server or Vite proxy). On AWS, set VITE_API_URL
// to the stack's ApiUrl output when building the site.
const BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

async function call(method, path, body) {
  const res = await fetch(BASE + path, {
    method,
    headers: body ? { "content-type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

export const getProjects = () => call("GET", "/projects");
export const startRun = (project, target) => call("POST", "/runs", { project, target, n: 100 });
export const getRun = (id) => call("GET", `/runs/${id}`);
export const requestFix = (id) => call("POST", `/runs/${id}/fix`);
