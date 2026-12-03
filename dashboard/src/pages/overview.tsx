import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty, VerdictChip } from "@/components/verdict"
import { fmt, useStore, VERDICT_COLOR, VERDICT_ORDER, type FixItem } from "@/lib/api"
import { href } from "@/lib/router"

export function NotReady() {
  const { status, statusError } = useStore()
  if (statusError) return <Empty>Can't reach the Soak service ({statusError}).</Empty>
  if (!status) return <Empty>Connecting…</Empty>
  const configured = Object.entries(status.configured)
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          {status.status === "loading" ? "Reading the pilot data through the DS2 Connector…" : "No data loaded yet"}
        </CardTitle>
        <CardDescription>
          {status.status === "error" || status.status === "unconfigured" ? status.error : "Each dataset needs its Connector endpoint and access token."}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-2 text-sm">
        {configured.map(([k, ok]) => {
          const rep = status.sources[k]
          return (
            <div key={k} className="flex items-center justify-between rounded-md border px-3 py-2">
              <span className="font-medium capitalize">{k}</span>
              <span className="text-muted-foreground">
                {!ok ? "not configured" : rep ? (rep.ok ? `${fmt(rep.rows)} records` : rep.error) : "waiting"}
              </span>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}

export function fixText(f: FixItem): string {
  switch (f.kind) {
    case "repeated_no_trace":
      return `${f.count} planned waterings in ${f.year} left no sign in the soil (${fmt(f.m3)} m³). Check whether they happened, the valve, or the sensor.`
    case "stuck":
      return `Soil sensor at ${f.depth} stuck at ${f.value}% for ${fmt(f.hours)} h (from ${f.from?.slice(0, 10)}).`
    case "out_of_range":
      return `Soil sensor at ${f.depth} sent ${f.count} impossible readings (below 0% or above 100%).`
    case "unlogged_water":
      return `${f.count} days the soil got wetter with no logged watering and no rain. Possibly unlogged water.`
    case "gap":
      return `${fmt(f.hours)} h without readings at ${f.depth}.`
    case "at_limit":
      return `Soil sensor pinned at its 200 cbar limit on ${f.count} days (${f.share}% of its readings). It may have lost contact with the soil.`
  }
}

export function OverviewPage() {
  const { status, overview, lang } = useStore()
  if (status?.status !== "ready" || !overview) return <NotReady />
  const o = overview.overview
  const labels = overview.labels
  const total = Math.max(1, o.waterings_logged)
  return (
    <div className="grid gap-4">
      <Card className="bg-primary text-primary-foreground">
        <CardContent className="py-6">
          <p className="text-sm opacity-70">Greek precision-agriculture pilot · {o.years ? `${o.years[0]}–${o.years[1]}` : ""}</p>
          <p className="mt-2 text-2xl leading-snug font-semibold md:text-3xl">
            Of <span className="num">{fmt(o.waterings_judged)}</span> planned waterings Soak could check against the soil on{" "}
            <span className="num">{fmt(o.fields_judged)}</span> fields, only{" "}
            <span className="num text-green-300">{fmt(o.counts.reached_roots)}</span> showed up at the roots.
          </p>
          <p className="mt-2 text-sm opacity-70">
            {fmt(o.counts.not_needed)} weren't needed (soil already wet or rain). {fmt(o.counts.no_trace)} left no sign in the soil, holding{" "}
            {fmt(o.m3_wasted)} m³ between them. {fmt(o.waterings_logged - o.waterings_judged)} had no usable soil readings, so Soak didn't judge them.
          </p>
          {o.refine && o.refine.status === "running" && (
            <p className="mt-2 text-xs opacity-70">
              Re-checking against hourly readings: {fmt(o.refine.done)} of {fmt(o.refine.total)} · {fmt(o.refine.changed)} verdicts refined so far
            </p>
          )}
        </CardContent>
      </Card>

      {o.budget && o.budget.seasons > 0 && (
        <Card>
          <CardHeader>
            <CardDescription>Season water budget · every complete season, from the irrigation plan itself</CardDescription>
            <CardTitle className="text-xl leading-snug">
              <span className="num">{fmt(o.budget.over_10)}</span> of <span className="num">{fmt(o.budget.seasons)}</span> seasons were allocated more than 10% above what the crop needed.
            </CardTitle>
            <CardDescription>
              Crop need = (crop water use − effective rain) ÷ irrigation efficiency. Allocated {fmt(o.budget.allocated_m3)} m³ against a need of{" "}
              {fmt(o.budget.need_m3)} m³.
            </CardDescription>
          </CardHeader>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-4">
        {[
          ["Waterings logged", o.waterings_logged],
          ["Waterings judged", o.waterings_judged],
          ["Fields judged", o.fields_judged],
          ["Sensor readings read", o.readings],
        ].map(([k, v]) => (
          <Card key={k as string}>
            <CardHeader>
              <CardDescription>{k}</CardDescription>
              <CardTitle className="num text-2xl">{fmt(v as number)}</CardTitle>
            </CardHeader>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle>Every watering, one verdict</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3">
            <div className="flex h-3 overflow-hidden rounded-full bg-muted">
              {VERDICT_ORDER.map((k) => (
                <div key={k} style={{ width: `${(o.counts[k] / total) * 100}%`, background: VERDICT_COLOR[k] }} />
              ))}
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {VERDICT_ORDER.map((k) => (
                <div key={k} className="flex items-center justify-between rounded-md border px-3 py-2">
                  <VerdictChip v={k} label={labels[k]} />
                  <span className="num text-sm font-medium">{fmt(o.counts[k])}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Check first</CardTitle>
            <CardDescription>Fields where waterings most often left no trace</CardDescription>
          </CardHeader>
          <CardContent>
            {o.worst && o.worst.no_trace > 0 ? (
              <a
                href={href({ page: "fields", field: o.worst.field })}
                className="block rounded-lg border p-4 transition hover:bg-accent"
              >
                <div className="text-xs text-muted-foreground">
                  Field {o.worst.label ?? o.worst.field} · {o.worst.year}
                </div>
                <div className="mt-1 text-lg font-semibold">
                  {o.worst.no_trace} waterings left no trace
                </div>
                <div className="text-sm text-muted-foreground">
                  {fmt(o.worst.m3_wasted)} m³ planned with no sign in the soil. Check whether they happened, the valve, or the sensor.
                </div>
              </a>
            ) : (
              <Empty>No field with repeated "no trace" waterings.</Empty>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Fix list</CardTitle>
          <CardDescription>For the agronomist: where to act first ({lang.toUpperCase()} sentences are on each watering)</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          {overview.fix.length === 0 && <Empty>Nothing to fix in the loaded data.</Empty>}
          {overview.fix.map((f, i) => (
            <a
              key={i}
              href={href({ page: "fields", field: f.field })}
              className="flex items-start gap-3 rounded-md border px-3 py-2 text-sm hover:bg-accent"
            >
              <span className="mt-0.5 shrink-0 rounded bg-muted px-1.5 py-0.5 text-xs font-medium">Field {f.label ?? f.field}</span>
              <span>{fixText(f)}</span>
            </a>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
