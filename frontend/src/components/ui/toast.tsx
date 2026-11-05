import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { cx } from "../../lib/cx";

type Tone = "info" | "success" | "danger";
interface ToastItem {
  id: number;
  message: string;
  tone: Tone;
}
type Notify = (message: string, tone?: Tone) => void;

const TTL_MS = 4000;
const MAX_VISIBLE = 3;
const ICON = { info: Info, success: CircleCheck, danger: CircleAlert } as const;
const TONE_CLASS: Record<Tone, string> = {
  info: "text-primary",
  success: "text-success",
  danger: "text-danger",
};

const ToastContext = createContext<Notify>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(0);

  const dismiss = useCallback(
    (id: number) => setItems((list) => list.filter((i) => i.id !== id)),
    [],
  );
  const notify = useCallback<Notify>(
    (message, tone = "info") => {
      const id = nextId.current++;
      setItems((list) => [...list.slice(1 - MAX_VISIBLE), { id, message, tone }]);
      setTimeout(() => dismiss(id), TTL_MS);
    },
    [dismiss],
  );
  const value = useMemo(() => notify, [notify]);

  return (
    <ToastContext value={value}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-4 bottom-[calc(6.5rem+env(safe-area-inset-bottom))] z-40 mx-auto flex max-w-sm flex-col gap-2"
      >
        <AnimatePresence initial={false}>
          {items.map((item) => {
            const Icon = ICON[item.tone];
            return (
              <m.div
                key={item.id}
                layout
                role={item.tone === "danger" ? "alert" : undefined}
                initial={{ opacity: 0, y: 16, scale: 0.96 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, scale: 0.96 }}
                transition={{ duration: 0.22 }}
                className="pointer-events-auto flex items-center gap-3 rounded-card border border-border bg-surface/90 py-2 pr-2 pl-4 shadow-glow backdrop-blur-xl"
              >
                <Icon className={cx("size-5 shrink-0", TONE_CLASS[item.tone])} aria-hidden />
                <p className="flex-1 text-sm">{item.message}</p>
                <button
                  type="button"
                  onClick={() => dismiss(item.id)}
                  aria-label={t("ui.dismiss")}
                  className="grid size-11 shrink-0 place-items-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
                >
                  <X className="size-4" aria-hidden />
                </button>
              </m.div>
            );
          })}
        </AnimatePresence>
      </div>
    </ToastContext>
  );
}
