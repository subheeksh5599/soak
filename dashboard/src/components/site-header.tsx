import { RefreshCw } from "lucide-react"
import { SidebarTrigger } from "@/components/ui/sidebar"
import { Separator } from "@/components/ui/separator"
import { Button } from "@/components/ui/button"
import { LANGS, useStore, type Lang } from "@/lib/api"

const TITLES: Record<string, string> = {
  overview: "Overview",
  fields: "Fields & waterings",
  seasons: "Season card",
  ask: "Ask",
  data: "Data & checks",
}

export function SiteHeader({ page }: { page: string }) {
  const { status, lang, setLang, reload } = useStore()
  const st = status?.status
  const sources = status ? Object.values(status.sources) : []
  const rows = sources.reduce((a, s) => a + (s.rows || 0), 0)
  return (
    <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center gap-2 border-b bg-background/90 px-4 backdrop-blur">
      <SidebarTrigger className="-ms-1" />
      <Separator orientation="vertical" className="mx-1 h-4" />
      <h1 className="text-sm font-medium">{TITLES[page]}</h1>
      <div className="ms-auto flex items-center gap-2">
        <span className="hidden items-center gap-1.5 text-xs text-muted-foreground md:flex">
          <span
            className={
              "size-2 rounded-full " +
              (st === "ready" ? "bg-green-600" : st === "error" ? "bg-red-600" : "animate-pulse bg-amber-500")
            }
          />
          {st === "ready"
            ? `Live via DS2 Connector · ${rows.toLocaleString("en-US")} records${status?.refine?.status === "running" ? ` · hourly re-check ${Math.round((status.refine.done / Math.max(1, status.refine.total)) * 100)}%` : ""}`
            : st === "error"
              ? "Connector error"
              : st === "loading"
                ? "Reading from the DS2 Connector…"
                : st === "unconfigured"
                  ? "Connector endpoints not set"
                  : "Not loaded"}
        </span>
        <select
          aria-label="Language"
          value={lang}
          onChange={(e) => setLang(e.target.value as Lang)}
          className="h-8 rounded-lg border border-input bg-background px-2 text-sm"
        >
          {LANGS.map((l) => (
            <option key={l.value} value={l.value}>
              {l.label}
            </option>
          ))}
        </select>
        <Button variant="outline" size="sm" onClick={() => reload()} disabled={st === "loading"}>
          <RefreshCw className={st === "loading" ? "animate-spin" : ""} />
          <span className="hidden sm:inline">Reload data</span>
        </Button>
      </div>
    </header>
  )
}
