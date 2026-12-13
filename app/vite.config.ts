import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The lab is a plain web app so any desktop shell (M13, not decided) can host it later.
export default defineConfig({
  plugins: [react()],
  server: { strictPort: true },
});
