import "@testing-library/jest-dom/vitest";

// The PWA plugin's virtual module only exists in a real Vite build; tests get a no-op service worker.
vi.mock("virtual:pwa-register/react", () => ({
  useRegisterSW: () => ({
    needRefresh: [false, () => {}],
    offlineReady: [false, () => {}],
    updateServiceWorker: async () => {},
  }),
}));
