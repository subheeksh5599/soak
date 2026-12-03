import { useEffect, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty } from "@/components/verdict"
import { api, fmt, useStore, type SourceReport } from "@/lib/api"
import { NotReady } from "./overview"

const NAMES: Record<string, string> = {
  irrigation: "Greek Irrigation Data",
  sensors: "Greek Soil and Weather Sensor Data",
  yields: "Greek Crop Yield Data",
  weather: "Weather (optional)",
}

export function DataPage() {
  const { status, overview } = useStore()
  const [open, setOpen] = useState<string | null>(null)
  const [raw, setRaw] = useState<SourceReport | null>(null)
  useEffect(() => {
    if (!open) return
    setRaw(null)
    api<SourceReport>(`/raw/${open}`).then(setRaw).catch(() => setRaw(null))
  }, [open])
  if (!status) return <NotReady />
  const sources = Object.entries(status.configured)
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Data through the DS2 Connector</CardTitle>
          <CardDescription>
            Every dataset is read on start-up from its Connector endpoint with its own access token. Nothing is stored on disk.
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b text-left">
                <th className="py-2">Dataset</th>
                <th>Status</th>
                <th className="text-right">Records</th>
                <th className="text-right">Pages</th>
                <th className="text-right">Seconds</th>
                <th />
              </tr>
            </thead>
            <tbody className="num">
              {sources.map(([k, configured]) => {
                const r = status.sources[k]
                return (
                  <tr key={k} className="border-b last:border-0">
                    <td className="py-2 font-medium">{NAMES[k] ?? k}</td>
                    <td className={r && !r.ok ? "text-red-600" : ""}>
                      {!configured ? "not configured" : !r ? "waiting" : r.ok ? (r.truncated ? "ok (page limit)" : "ok") : r.error}
                    </td>
                    <td className="text-right">{r ? fmt(r.rows) : "—"}</td>
                    <td className="text-right">{r ? r.pages : "—"}</td>
                    <td className="text-right">{r ? fmt(r.seconds, 1) : "—"}</td>
                    <td className="text-right">
                      {r?.ok && (
                        <button onClick={() => setOpen(open === k ? null : k)} className="text-xs underline underline-offset-2">
                          {open === k ? "Hide" : "Raw records"}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {open && (
            <div className="mt-3">
              <p className="mb-1 text-xs text-muted-foreground">
                First records of {NAMES[open]} exactly as the Connector returned them
                {raw?.endpoint ? ` · ${raw.endpoint}` : ""}
              </p>
              <pre className="num max-h-80 overflow-auto rounded-md bg-muted p-3 text-xs">
                {raw ? JSON.stringify(raw.sample, null, 2) : "Loading…"}
              </pre>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Rules Soak uses</CardTitle>
            <CardDescription>Plain rules decide every verdict. The language model only words the sentence.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-1 text-sm">
            {Object.entries(status.rules).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b py-1 last:border-0">
                <span className="text-muted-foreground">{k.replaceAll("_", " ")}</span>
                <span className="num text-right font-medium">{String(v)}</span>
              </div>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Coverage and quality</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-1 text-sm">
            {overview ? (
              <>
                <Line k="Waterings logged" v={fmt(overview.overview.waterings_logged)} />
                <Line k="With soil readings to judge them" v={fmt(overview.overview.waterings_judged)} />
                <Line k="Fields with logged waterings" v={fmt(overview.overview.fields)} />
                <Line k="Fields with soil sensors" v={fmt(overview.overview.sensor_fields)} />
                <Line k="Duplicate log rows" v={fmt(overview.overview.duplicates)} />
                <Line
                  k="Language model"
                  v={status.writer.enabled ? `${status.writer.model} · ${status.writer.accepted} accepted · ${status.writer.rejected} rejected` : "off (ready-written sentences)"}
                />
              </>
            ) : (
              <Empty>Loads once the data is in.</Empty>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function Line({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3 border-b py-1 last:border-0">
      <span className="text-muted-foreground">{k}</span>
      <span className="num text-right font-medium">{v}</span>
    </div>
  )
}
