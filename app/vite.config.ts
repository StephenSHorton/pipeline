import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The web front end. In the Tauri window it calls the Rust commands directly; in a browser during development it
// reaches the same commands through the dev bridge (app/core/src/bin/bridge.rs), proxied here at /api.
// PIPELINE_BRIDGE: the bridge's port (default 5288).
const bridge = `http://127.0.0.1:${process.env.PIPELINE_BRIDGE ?? "5288"}`;

export default defineConfig({
  plugins: [react()],
  clearScreen: false,
  server: { strictPort: true, proxy: { "/api": { target: bridge, changeOrigin: true } } },
  build: { chunkSizeWarningLimit: 1500 },
});
