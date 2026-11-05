import { useRegisterSW } from "virtual:pwa-register/react";
import { Download, RefreshCw, Share, WifiOff, X } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router";
import { useRecorder } from "../features/recorder/use-recorder";
import { Button } from "./ui/button";

const INSTALL_DISMISSED_KEY = "murmur.installDismissed";

/** Chromium-only event, not in lib.dom. */
interface BeforeInstallPromptEvent extends Event {
  prompt(): Promise<void>;
}

const subscribeOnline = (cb: () => void) => {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
};

const BANNER =
  "flex items-center gap-3 rounded-card border bg-surface/90 px-4 py-2 text-sm shadow-card backdrop-blur-xl";

function OfflineBanner() {
  const { t } = useTranslation();
  const online = useSyncExternalStore(subscribeOnline, () => navigator.onLine);
  if (online) return null;
  return (
    <div role="status" className={`${BANNER} border-warning/40`}>
      <WifiOff className="size-5 shrink-0 text-warning" aria-hidden />
      <p>{t("pwa.offline")}</p>
    </div>
  );
}

/** registerType "prompt": a new version waits until the user reloads, never during a recording. */
function UpdateBanner() {
  const { t } = useTranslation();
  const { state } = useRecorder();
  const {
    needRefresh: [needRefresh, setNeedRefresh],
    updateServiceWorker,
  } = useRegisterSW();
  if (!needRefresh || state.phase !== "idle") return null;
  return (
    <div role="status" className={`${BANNER} border-primary/40`}>
      <RefreshCw className="size-5 shrink-0 text-primary" aria-hidden />
      <p className="flex-1">{t("pwa.update")}</p>
      <Button onClick={() => void updateServiceWorker(true)}>{t("pwa.reload")}</Button>
      <DismissButton onClick={() => setNeedRefresh(false)} />
    </div>
  );
}

function DismissButton({ onClick }: { onClick: () => void }) {
  const { t } = useTranslation();
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={t("ui.dismiss")}
      className="-mr-2 grid size-11 shrink-0 place-items-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
    >
      <X className="size-5" aria-hidden />
    </button>
  );
}

const isStandalone = () =>
  window.matchMedia?.("(display-mode: standalone)").matches ||
  (navigator as Navigator & { standalone?: boolean }).standalone === true;

// iPadOS reports itself as a Mac; touch points tell them apart.
const isIos = () =>
  /iphone|ipad|ipod/i.test(navigator.userAgent) ||
  (navigator.userAgent.includes("Macintosh") && navigator.maxTouchPoints > 1);

function readDismissed(): boolean {
  try {
    return localStorage.getItem(INSTALL_DISMISSED_KEY) === "1";
  } catch {
    return false;
  }
}

// Floats above the bottom nav: the install prompt arrives late, and an in-flow banner would push
// the page down (layout shift) and become the page's largest paint.
const INSTALL_BAR = `${BANNER} fixed inset-x-3 bottom-[calc(5.5rem+max(0.75rem,env(safe-area-inset-bottom)))] z-20 mx-auto max-w-md border-border`;

/** Android/desktop Chromium: real install button. iOS Safari: how to add to the home screen. */
function InstallHint() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const [prompt, setPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [dismissed, setDismissed] = useState(readDismissed);

  useEffect(() => {
    const onPrompt = (e: Event) => {
      e.preventDefault();
      setPrompt(e as BeforeInstallPromptEvent);
    };
    const onInstalled = () => setPrompt(null);
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  const dismiss = () => {
    setDismissed(true);
    try {
      localStorage.setItem(INSTALL_DISMISSED_KEY, "1");
    } catch {
      // the hint comes back next visit
    }
  };

  // Only on the overview: on /record or a detail page it would cover controls.
  if (dismissed || pathname !== "/" || isStandalone()) return null;
  if (prompt) {
    return (
      <div className={INSTALL_BAR}>
        <Download className="size-5 shrink-0 text-primary" aria-hidden />
        <p className="flex-1">{t("pwa.install")}</p>
        <Button
          onClick={() => {
            void prompt.prompt();
            setPrompt(null);
          }}
        >
          {t("pwa.installButton")}
        </Button>
        <DismissButton onClick={dismiss} />
      </div>
    );
  }
  if (!isIos()) return null;
  return (
    <div className={INSTALL_BAR}>
      <Share className="size-5 shrink-0 text-primary" aria-hidden />
      <p className="flex-1">{t("pwa.iosInstall")}</p>
      <DismissButton onClick={dismiss} />
    </div>
  );
}

export function PwaHints() {
  return (
    <>
      <div className="mx-auto max-w-2xl space-y-2 px-4 pt-3 empty:hidden">
        <OfflineBanner />
        <UpdateBanner />
      </div>
      <InstallHint />
    </>
  );
}
