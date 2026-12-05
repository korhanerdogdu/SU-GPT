import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { Toaster } from "sonner";
import App from "./App";
import { AuthProvider } from "./contexts/AuthContext";
import { ThemeProvider, useTheme } from "./contexts/ThemeContext";
import { LocaleProvider } from "./contexts/LocaleContext";
import { IconAlert, IconCircleCheck, IconCircleX, IconInfo, IconSpinner } from "./components/icons";
import "virtual:advisu-tokens.css";
import "./index.css";

/** Toasts use the product's own status glyphs and follow the resolved theme. */
function BrandToaster() {
  const { resolvedTheme } = useTheme();
  return (
    <Toaster
      position="top-right"
      theme={resolvedTheme}
      richColors
      closeButton
      icons={{
        success: <IconCircleCheck className="h-[18px] w-[18px]" />,
        info: <IconInfo className="h-[18px] w-[18px]" />,
        warning: <IconAlert className="h-[18px] w-[18px]" />,
        error: <IconCircleX className="h-[18px] w-[18px]" />,
        loading: <IconSpinner className="h-[18px] w-[18px] animate-spin" />,
      }}
      toastOptions={{ style: { borderRadius: 14, fontFamily: "inherit" } }}
    />
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <LocaleProvider>
        <ThemeProvider>
          <AuthProvider>
            <App />
            <BrandToaster />
          </AuthProvider>
        </ThemeProvider>
      </LocaleProvider>
    </BrowserRouter>
  </React.StrictMode>
);
