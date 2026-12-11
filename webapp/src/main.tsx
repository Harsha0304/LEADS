import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import PublicForm from "./pages/PublicForm";
import "./styles.css";
import "./premium.css";

// /f/<token> is the public enquiry form for ads and websites: no sign-in, no app shell.
const form = window.location.pathname.match(/^\/f\/([\w-]+)\/?$/);

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {form ? <PublicForm token={form[1]} /> : <BrowserRouter><App /></BrowserRouter>}
  </React.StrictMode>
);
