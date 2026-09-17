import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import * as SwitchPrimitive from "@radix-ui/react-switch";
import { AlertTriangle, CircleHelp, Loader2, RefreshCw, SearchX } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";
import { cn } from "@/utils/cn";
import { ApiError } from "@/services/api";

/* ---------------- Button ---------------- */
type Variant = "primary" | "secondary" | "ghost" | "outline";
export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; loading?: boolean }>(
  ({ className, variant = "secondary", size = "md", loading, children, disabled, ...props }, ref) => (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-7 px-2.5 text-xs" : "h-9 px-3.5 text-sm",
        variant === "primary" && "bg-accent text-[#15110a] hover:brightness-105",
        variant === "secondary" && "bg-elevated text-ink border border-line hover:border-line-strong",
        variant === "outline" && "border border-line-strong text-ink hover:bg-panel-2",
        variant === "ghost" && "text-ink-2 hover:bg-panel-2 hover:text-ink",
        className,
      )}
      {...props}
    >
      {loading && <Loader2 className="size-3.5 animate-spin" />}
      {children}
    </button>
  ),
);
Button.displayName = "Button";

/* ---------------- Card ---------------- */
export function Card({ className, children, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cn("panel", className)} {...props}>
      {children}
    </div>
  );
}

export function CardHeader({ title, eyebrow, actions, info, className }: { title: ReactNode; eyebrow?: ReactNode; actions?: ReactNode; info?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-start justify-between gap-3 border-b border-line px-4 py-3", className)}>
      <div className="min-w-0">
        {eyebrow && <div className="eyebrow mb-0.5">{eyebrow}</div>}
        <div className="flex items-center gap-1.5 text-sm font-semibold text-ink">
          {title}
          {info && <InfoTip>{info}</InfoTip>}
        </div>
      </div>
      {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
    </div>
  );
}

/* ---------------- Badge ---------------- */
export function Badge({ children, tone = "neutral", className }: { children: ReactNode; tone?: "neutral" | "accent" | "teal" | "warn" | "danger" | "ok"; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[10.5px] font-medium uppercase tracking-wider",
        tone === "neutral" && "bg-panel-2 text-muted border border-line",
        tone === "accent" && "bg-accent-soft text-accent",
        tone === "teal" && "bg-teal/15 text-teal",
        tone === "warn" && "bg-warn/15 text-warn",
        tone === "danger" && "bg-danger/15 text-danger",
        tone === "ok" && "bg-ok/15 text-ok",
        className,
      )}
    >
      {children}
    </span>
  );
}

/* ---------------- Select ---------------- */
export function Select({ label, className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement> & { label?: string }) {
  const select = (
    <select
      className={cn(
        "h-8 w-full min-w-0 appearance-none rounded-md border border-line bg-elevated bg-[length:14px] bg-[right_8px_center] bg-no-repeat pl-2.5 pr-7 text-[13px] text-ink hover:border-line-strong",
        "bg-[url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 24 24%22 fill=%22none%22 stroke=%22%238b96a5%22 stroke-width=%222%22><path d=%22m6 9 6 6 6-6%22/></svg>')]",
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
  if (!label) return select;
  return (
    <label className="flex min-w-0 flex-col gap-1">
      <span className="eyebrow">{label}</span>
      {select}
    </label>
  );
}

/* ---------------- Segmented ---------------- */
export function Segmented<T extends string>({ value, onChange, options, size = "md", label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode; disabled?: boolean; title?: string }[]; size?: "sm" | "md"; label?: string;
}) {
  return (
    <div className="flex flex-col gap-1">
      {label && <span className="eyebrow">{label}</span>}
      <div role="radiogroup" aria-label={label} className="inline-flex rounded-md border border-line bg-panel-2 p-0.5">
        {options.map((o) => (
          <button
            key={o.value}
            role="radio"
            aria-checked={value === o.value}
            disabled={o.disabled}
            title={o.title}
            onClick={() => onChange(o.value)}
            className={cn(
              "rounded px-2.5 font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40",
              size === "sm" ? "h-6 text-[11.5px]" : "h-7 text-xs",
              value === o.value ? "bg-elevated text-ink shadow-sm ring-1 ring-line" : "text-muted hover:text-ink",
            )}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/* ---------------- Tooltip ---------------- */
export function Tip({ content, children, side = "top" }: { content: ReactNode; children: ReactNode; side?: "top" | "bottom" | "left" | "right" }) {
  return (
    <TooltipPrimitive.Root delayDuration={150}>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content side={side} sideOffset={6} className="fade-in z-50 max-w-xs rounded-md border border-line bg-elevated px-3 py-2 text-xs leading-relaxed text-ink-2 shadow-lg">
          {content}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  );
}

export function InfoTip({ children, label = "Methodology note" }: { children: ReactNode; label?: string }) {
  return (
    <Tip content={children}>
      <button aria-label={label} className="inline-flex text-muted hover:text-accent">
        <CircleHelp className="size-3.5" />
      </button>
    </Tip>
  );
}

/* ---------------- Tabs ---------------- */
export const Tabs = TabsPrimitive.Root;
export function TabsList({ className, ...props }: TabsPrimitive.TabsListProps) {
  return <TabsPrimitive.List className={cn("inline-flex gap-1 border-b border-line", className)} {...props} />;
}
export function TabsTrigger({ className, ...props }: TabsPrimitive.TabsTriggerProps) {
  return (
    <TabsPrimitive.Trigger
      className={cn(
        "-mb-px border-b-2 border-transparent px-3 py-2 text-[13px] font-medium text-muted transition-colors hover:text-ink data-[state=active]:border-accent data-[state=active]:text-ink",
        className,
      )}
      {...props}
    />
  );
}
export const TabsContent = TabsPrimitive.Content;

/* ---------------- Switch ---------------- */
export function Switch({ checked, onCheckedChange, label, disabled }: { checked: boolean; onCheckedChange: (v: boolean) => void; label: ReactNode; disabled?: boolean }) {
  return (
    <label className={cn("flex cursor-pointer items-center justify-between gap-3 text-[13px] text-ink-2", disabled && "cursor-not-allowed opacity-50")}>
      <span>{label}</span>
      <SwitchPrimitive.Root
        checked={checked}
        disabled={disabled}
        onCheckedChange={onCheckedChange}
        className="relative h-[18px] w-8 shrink-0 rounded-full border border-line bg-panel-2 transition-colors data-[state=checked]:border-accent data-[state=checked]:bg-accent"
      >
        <SwitchPrimitive.Thumb className="block size-3 translate-x-0.5 rounded-full bg-muted transition-transform data-[state=checked]:translate-x-[15px] data-[state=checked]:bg-[#15110a]" />
      </SwitchPrimitive.Root>
    </label>
  );
}

/* ---------------- States ---------------- */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("skeleton rounded-md", className)} />;
}

export function LoadingBlock({ label = "Loading", className }: { label?: string; className?: string }) {
  return (
    <div role="status" aria-live="polite" className={cn("flex h-full min-h-32 items-center justify-center gap-2 text-sm text-muted", className)}>
      <Loader2 className="size-4 animate-spin text-accent" />
      {label}…
    </div>
  );
}

export function ErrorState({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const message = error instanceof ApiError ? error.message : error instanceof Error ? error.message : "Something went wrong.";
  const unavailable = error instanceof ApiError && error.status === 422;
  return (
    <div role="alert" className={cn("flex h-full min-h-32 flex-col items-center justify-center gap-2 px-6 text-center", className)}>
      <AlertTriangle className={cn("size-5", unavailable ? "text-warn" : "text-danger")} />
      <div className="max-w-md text-sm text-ink-2">{message}</div>
      {onRetry && !unavailable && (
        <Button size="sm" variant="ghost" onClick={onRetry}>
          <RefreshCw className="size-3" /> Retry
        </Button>
      )}
    </div>
  );
}

export function EmptyState({ title, children, icon, className }: { title: string; children?: ReactNode; icon?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex h-full min-h-32 flex-col items-center justify-center gap-2 px-6 text-center", className)}>
      <div className="text-muted">{icon ?? <SearchX className="size-5" />}</div>
      <div className="text-sm font-medium text-ink">{title}</div>
      {children && <div className="max-w-md text-[13px] leading-relaxed text-muted">{children}</div>}
    </div>
  );
}

export function Callout({ tone = "neutral", title, children, className }: { tone?: "neutral" | "warn" | "accent"; title?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div
      className={cn(
        "rounded-md border px-3 py-2.5 text-[12.5px] leading-relaxed",
        tone === "neutral" && "border-line bg-panel-2 text-ink-2",
        tone === "warn" && "border-warn/40 bg-warn/10 text-ink-2",
        tone === "accent" && "border-accent/40 bg-accent-soft/60 text-ink-2",
        className,
      )}
    >
      {title && <div className="mb-0.5 font-semibold text-ink">{title}</div>}
      {children}
    </div>
  );
}

export function Stat({ label, value, sub, className, info }: { label: ReactNode; value: ReactNode; sub?: ReactNode; className?: string; info?: ReactNode }) {
  return (
    <div className={cn("min-w-0", className)}>
      <div className="eyebrow flex items-center gap-1">
        {label}
        {info && <InfoTip>{info}</InfoTip>}
      </div>
      <div className="num mt-1 truncate text-xl font-semibold text-ink">{value}</div>
      {sub && <div className="mt-0.5 truncate text-xs text-muted">{sub}</div>}
    </div>
  );
}

export function Warnings({ items }: { items?: (string | null | undefined)[] }) {
  const list = (items ?? []).filter(Boolean) as string[];
  if (!list.length) return null;
  return (
    <div className="flex flex-col gap-1.5">
      {list.map((w) => (
        <Callout key={w} tone="warn">
          {w}
        </Callout>
      ))}
    </div>
  );
}
