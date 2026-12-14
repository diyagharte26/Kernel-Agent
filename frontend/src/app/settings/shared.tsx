import { Loader2 } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api } from "../../lib/api";
import { cx } from "../../components/ui";

/* Load one resource for a settings page, with a way to load it again after a change. */
export function useLoad<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    try {
      setData(await api<T>(path));
      setError("");
    } catch (err) {
      setError((err as Error).message);
    }
  }, [path]);
  useEffect(() => { void reload(); }, [reload]);
  return { data, error, reload, setData };
}

export function Pending({ error }: { error: string }) {
  return error
    ? <p role="alert" className="text-sm text-danger">{error}</p>
    : <p className="flex items-center gap-2 text-sm text-muted" role="status"><Loader2 size={14} className="animate-spin" aria-hidden />Loading</p>;
}

/* A list drawn as rows inside one bordered box, separated by hairlines. */
export function Rows({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("pane overflow-hidden rounded-2xl border border-line bg-surface [&>*+*]:border-t [&>*+*]:border-line", className)}>{children}</div>;
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-3">
      <h2 className="text-[15px] font-medium">{children}</h2>
      {aside}
    </div>
  );
}

export const th = "px-4 py-2 text-left text-xs font-medium text-muted";
export const td = "px-4 py-2.5 align-top text-sm";
