import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // During development the UI runs on its own port and forwards API calls.
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
