import { VERDICT_COLOR, type VerdictKey } from "@/lib/api"
import { cn } from "@/lib/utils"

export function VerdictChip({ v, label, className }: { v: VerdictKey; label: string; className?: string }) {
  return (
    <span
      className={cn("inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium", className)}
      style={{ color: VERDICT_COLOR[v], background: `color-mix(in srgb, ${VERDICT_COLOR[v]} 12%, transparent)` }}
    >
      <span className="size-1.5 rounded-full" style={{ background: VERDICT_COLOR[v] }} />
      {label}
    </span>
  )
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">{children}</div>
}
