import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app";
import "./lib/i18n";
import "./styles/index.css";

const root = document.getElementById("root");
if (!root) throw new Error("#root missing");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
