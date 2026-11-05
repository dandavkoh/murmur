import * as m from "motion/react-m";
import { type ReactNode, useEffect } from "react";

const STAGGER_S = 0.03;

/** The first page after load appears at once: an entrance fade would only delay the first paint. */
let isFirstPage = true;

/** Fade + 8 px slide on route change (key it by pathname). MotionConfig drops the slide for reduced motion. */
export function PageTransition({ children }: { children: ReactNode }) {
  const skipEnter = isFirstPage;
  useEffect(() => {
    isFirstPage = false;
  }, []);
  return (
    <m.div
      initial={skipEnter ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22, ease: "easeOut" }}
    >
      {children}
    </m.div>
  );
}

/** Staggered entrance for list items and sections (e.g. a finished protocol revealing block by block). */
export function Reveal({
  index = 0,
  className,
  children,
}: {
  index?: number;
  className?: string;
  children: ReactNode;
}) {
  return (
    <m.div
      className={className}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: "easeOut", delay: index * STAGGER_S }}
    >
      {children}
    </m.div>
  );
}
