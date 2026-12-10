import { createRoot } from "react-dom/client";

import { App } from "./App";
import "./styles/application.css";

const rootElement = document.getElementById("root");

if (rootElement === null) {
  throw new Error("The application root element is missing.");
}

createRoot(rootElement).render(<App />);
