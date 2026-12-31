import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig(({ mode }) => ({
  plugins: [vue()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  ...(mode === "mobile"
    ? {
        build: {
          lib: {
            entry: "ui/mobile/main.ts",
            formats: ["iife"],
            name: "PalmHome",
            fileName: () => "home.js",
            cssFileName: "home",
          },
          outDir: "android/app/src/main/assets/vue",
          emptyOutDir: true,
          target: "chrome99",
        },
      }
    : {
        root: "ui/desktop",
        build: { outDir: "../../dist/web", emptyOutDir: true },
      }),
}));
