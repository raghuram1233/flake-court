import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, API calls go to the local server (python backend/local_server.py).
const api = { target: "http://localhost:8000", changeOrigin: true };

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/projects": api, "/runs": api } },
});
