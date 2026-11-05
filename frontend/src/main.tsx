import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app";
import { i18nReady } from "./lib/i18n";
import "./styles/index.css";

const root = document.getElementById("root");
if (!root) throw new Error("#root missing");
void i18nReady.then(() =>
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  ),
);
