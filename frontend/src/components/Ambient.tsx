import { motion, useReducedMotion, useScroll, useTransform } from "framer-motion";
import type { RefObject } from "react";

/* The light behind the glass of the introduction and the token screen: a faint grid and three soft pools of the
   accent colour that drift a little as the page scrolls. Fixed to the window, so every glass surface has some of it
   behind it. Decoration only, hidden from assistive technology. */
export function Ambient({ scroller }: { scroller?: RefObject<HTMLElement | null> }) {
  const reduced = useReducedMotion();
  const { scrollYProgress } = useScroll(scroller ? { container: scroller } : undefined);
  const up = useTransform(scrollYProgress, [0, 1], [0, reduced ? 0 : -180]);
  const down = useTransform(scrollYProgress, [0, 1], [0, reduced ? 0 : 140]);
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="ambient-grid absolute inset-0" />
      <motion.div style={{ y: up }} className="ambient-orb ambient-orb-a -left-[12%] -top-[22%] size-[760px]" />
      <motion.div style={{ y: down }} className="ambient-orb ambient-orb-b -right-[14%] top-[22%] size-[680px]" />
      <motion.div style={{ y: down }} className="ambient-orb ambient-orb-b left-[30%] top-[52%] size-[640px] opacity-60" />
      <motion.div style={{ y: up }} className="ambient-orb ambient-orb-c -bottom-[30%] left-[22%] size-[720px]" />
    </div>
  );
}
