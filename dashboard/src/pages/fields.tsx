import { useEffect, useMemo, useState } from "react"
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis, Bar, ComposedChart } from "recharts"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Empty, VerdictChip } from "@/components/verdict"
import { api, fmt, useStore, VERDICT_COLOR, type FieldAdvice, type FieldDetail, type WateringDetail } from "@/lib/api"
import { go, href } from "@/lib/router"
import { NotReady, fixText } from "./overview"
import { useT } from "@/lib/i18n"

const DEPTH_COLORS = ["#0891b2", "#2563eb", "#7c3aed", "#db2777", "#ea580c"]

export function FieldsPage({ field, watering }: { field?: string; watering?: string }) {
  const { status, fields } = useStore()
  const { t, crop } = useT()
  const [q, setQ] = useState("")
  const list = useMemo(
    () =>
      (fields ?? [])
        .filter((f) => `${f.label} ${f.crop ?? ""} ${crop(f.crop)} ${f.field}`.toLowerCase().includes(q.toLowerCase()))
        .sort((a, b) => b.judged - a.judged || a.label.localeCompare(b.label)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [fields, q, crop],
  )
  useEffect(() => {
    if (!field && list.length) go({ page: "fields", field: list[0].field })
  }, [field, list])
  if (status?.status !== "ready" || !fields) return <NotReady />
  return (
    <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
      <Card className="lg:sticky lg:top-18 lg:max-h-[calc(100svh-6rem)] lg:self-start lg:overflow-hidden">
        <CardHeader className="pb-2">
          <CardTitle>{t("f.title")}</CardTitle>
          <Input placeholder={t("f.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        </CardHeader>
        <CardContent className="max-h-96 overflow-y-auto overscroll-contain lg:max-h-[calc(100svh-14rem)]">
          <div className="grid gap-1">
            {list.map((f) => (
              <a
                key={f.field}
                href={href({ page: "fields", field: f.field })}
                className={
                  "flex items-center justify-between rounded-md px-2 py-1.5 text-sm hover:bg-accent " +
                  (f.field === field ? "bg-accent font-medium" : "")
                }
              >
                <span className="truncate">
                  {f.label}
                  {f.crop && <span className="ms-1.5 text-xs text-muted-foreground">{crop(f.crop)}</span>}
                </span>
                <span className="num text-xs text-muted-foreground">
                  {f.judged}/{f.waterings}
                  {f.no_trace > 0 && <span className="ms-1 text-red-600">·{f.no_trace}</span>}
                </span>
              </a>
            ))}
          </div>
        </CardContent>
      </Card>
      {field ? <FieldView key={field} field={field} watering={watering} /> : <Empty>{t("f.pick")}</Empty>}
    </div>
  )
}

function FieldView({ field, watering }: { field: string; watering?: string }) {
  const { lang } = useStore()
  const { t, crop } = useT()
  const [data, setData] = useState<FieldDetail | null>(null)
  const [err, setErr] = useState("")
  const [year, setYear] = useState<number | null>(null)
  useEffect(() => {
    setData(null)
    api<FieldDetail>(`/field/${encodeURIComponent(field)}?lang=${lang}`)
      .then((d) => {
        setData(d)
        const judged = new Map<number, number>()
        for (const v of d.verdicts) if (v.verdict !== "no_sensor") judged.set(v.year, (judged.get(v.year) ?? 0) + 1)
        const best = [...judged.entries()].sort((a, b) => b[1] - a[1] || b[0] - a[0])[0]?.[0]
        setYear((y) => y ?? best ?? d.verdicts.at(-1)?.year ?? null)
      })
      .catch((e) => setErr(String(e)))
  }, [field, lang])

  const years = useMemo(() => [...new Set((data?.verdicts ?? []).map((v) => v.year))].sort(), [data])
  const vs = useMemo(() => (data?.verdicts ?? []).filter((v) => !year || v.year === year), [data, year])
  const depths = Object.keys(data?.series.depths ?? {})
  const [advice, setAdvice] = useState<FieldAdvice | null>(null)
  useEffect(() => {
    setAdvice(null)
    if (!year) return
    api<FieldAdvice>(`/field/${encodeURIComponent(field)}/advice?year=${year}&lang=${lang}`)
      .then(setAdvice)
      .catch(() => setAdvice(null))
  }, [field, year, lang])
  const isTension = data?.series.unit === "cbar"
  const chart = useMemo(() => {
    if (!data) return []
    const m = new Map<string, Record<string, number | string>>()
    for (const d of depths)
      for (const [day, val] of data.series.depths[d]) {
        if (year && !day.startsWith(String(year))) continue
        const row = m.get(day) ?? { day }
        row[d] = val
        m.set(day, row)
      }
    for (const v of data.verdicts) {
      if (year && v.year !== year) continue
      if (!m.has(v.date)) m.set(v.date, { day: v.date })
    }
    for (const [day, mm] of data.series.rain) {
      if (year && !day.startsWith(String(year))) continue
      const row = m.get(day) ?? { day }
      row.rain = mm
      m.set(day, row)
    }
    return [...m.values()].sort((a, b) => String(a.day).localeCompare(String(b.day)))
  }, [data, depths, year])

  if (err) return <Empty>{err}</Empty>
  if (!data) return <Empty>{t("f.reading", { field })}</Empty>
  const season = data.seasons.find((s) => s.year === year)
  const tension = data.series.unit === "cbar"
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>
                {t("field", { label: data.label })}
                {data.crop && <span className="ms-2 text-sm font-normal text-muted-foreground">{crop(data.crop)}</span>}
              </CardTitle>
              <CardDescription>
                {tension ? t("f.tension") : depths.length ? t("f.sensorsAt", { depths: depths.join(", ") }) : t("f.noSensor")}
                {season?.area_stremma ? ` · ${t("f.stremma", { n: fmt(season.area_stremma, 1) })}` : ""}
              </CardDescription>
            </div>
            <div className="flex flex-wrap gap-1">
              {years.map((y) => (
                <button
                  key={y}
                  onClick={() => setYear(y)}
                  className={
                    "rounded-md border px-2 py-1 text-xs " + (y === year ? "bg-primary text-primary-foreground" : "hover:bg-accent")
                  }
                >
                  {y}
                </button>
              ))}
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {chart.length ? (
            <div className="h-64 w-full">
              <ResponsiveContainer>
                <ComposedChart data={chart} margin={{ left: -16, right: 8, top: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="day" tick={{ fontSize: 11 }} minTickGap={40} />
                  <YAxis yAxisId="soil" tick={{ fontSize: 11 }} unit={isTension ? "" : "%"} domain={isTension ? [0, 200] : ["auto", "auto"]} reversed={isTension} />
                  {isTension && <ReferenceLine yAxisId="soil" y={10} stroke="#16a34a" strokeDasharray="4 4" label={{ value: t("chart.wet"), fontSize: 10, position: "insideTopLeft" }} />}
                  {isTension && <ReferenceLine yAxisId="soil" y={30} stroke="#d97706" strokeDasharray="4 4" label={{ value: t("chart.timeToWater"), fontSize: 10, position: "insideTopLeft" }} />}
                  <YAxis yAxisId="rain" orientation="right" hide />
                  <Tooltip contentStyle={{ fontSize: 12 }} />
                  <Bar yAxisId="rain" dataKey="rain" name={t("chart.rain")} fill="#93c5fd" barSize={4} />
                  {depths.map((d, i) => (
                    <Line
                      key={d}
                      yAxisId="soil"
                      type="monotone"
                      dataKey={d}
                      name={d === "tension" ? t("chart.tension") : t("chart.soil", { depth: d })}
                      stroke={DEPTH_COLORS[i % DEPTH_COLORS.length]}
                      dot={false}
                      strokeWidth={1.6}
                      connectNulls
                    />
                  ))}
                  {vs.map((v) => (
                    <ReferenceLine
                      key={v.id}
                      yAxisId="soil"
                      x={v.date}
                      stroke={VERDICT_COLOR[v.verdict]}
                      strokeOpacity={v.id === watering ? 1 : 0.45}
                      strokeWidth={v.id === watering ? 2.5 : 1}
                    />
                  ))}
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <Empty>{t("f.noReadings")}</Empty>
          )}
          <p className="mt-2 text-xs text-muted-foreground">
            {isTension ? t("f.captionTension") : t("f.captionMoisture")}
          </p>
        </CardContent>
      </Card>

      {watering && <WateringCard id={watering} />}

      <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
        <Card>
          <CardHeader>
            <CardTitle>{t("f.wateringsIn", { year: String(year ?? "") })}</CardTitle>
            <CardDescription>{t("f.wateringsCount", { n: vs.length })}</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2">
            {vs.length === 0 && <Empty>{t("f.noWaterings")}</Empty>}
            {vs.map((v) => (
              <a
                key={v.id}
                href={href({ page: "fields", field, watering: v.id })}
                className={"grid gap-1 rounded-md border px-3 py-2 hover:bg-accent " + (v.id === watering ? "ring-2 ring-ring" : "")}
              >
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="num font-medium">{v.date}</span>
                  {v.m3 !== null && <span className="num text-muted-foreground">{fmt(v.m3, 1)} m³</span>}
                  <VerdictChip v={v.verdict} className="ms-auto" />
                </div>
                <p className="text-sm text-muted-foreground">{v.sentence}</p>
              </a>
            ))}
          </CardContent>
        </Card>
        <div className="grid content-start gap-4">
          {season && (
            <Card>
              <CardHeader>
                <CardTitle>{t("s.title", { year: String(season.year) })}</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-1 text-sm">
                {season.budget?.need_m3 != null && (
                  <>
                    <Row k={t("s.need")} v={`${fmt(season.budget.need_m3)} m³`} />
                    <Row k={t("s.allocated")} v={`${fmt(season.budget.allocated_m3)} m³ (${(season.budget.over_pct ?? 0) > 0 ? "+" : ""}${fmt(season.budget.over_pct)}%)`} />
                  </>
                )}
                <Row k={t("s.logged")} v={`${fmt(season.m3_total)} m³`} />
                <Row k={t("s.wasted")} v={`${fmt(season.m3_no_sign_or_not_needed)} m³`} />
                <Row k={t("s.perStremma")} v={season.m3_per_stremma !== null ? `${fmt(season.m3_per_stremma, 1)} m³` : "—"} />
                <Row k={t("s.yieldPerStremma")} v={season.yield_per_stremma_kg !== null ? `${fmt(season.yield_per_stremma_kg)} kg` : "—"} />
                <Row k={t("s.yieldPerM3")} v={season.kg_per_m3 !== null ? `${fmt(season.kg_per_m3, 2)} kg` : "—"} />
                {season.peer_rank && (
                  <Row
                    k={t("s.rank", { crop: crop(season.crop) })}
                    v={t("s.rankValue", { rank: season.peer_rank, count: season.peer_count, median: fmt(season.peer_median_kg_per_m3, 2) })}
                  />
                )}
                {advice && advice.year === season.year && (
                  <div className="mt-3 rounded-md border-s-4 border-primary bg-primary/10 px-3 py-2">
                    <p className="text-xs font-semibold tracking-wide uppercase">{t("s.next")}</p>
                    <div className="mt-1 grid gap-1">
                      {advice.sentences.map((s, i) => (
                        <p key={i}>{s}</p>
                      ))}
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
          {(data.checks.length > 0 || data.unlogged.length > 0) && (
            <Card>
              <CardHeader>
                <CardTitle>{t("f.checks")}</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-2 text-sm">
                {data.checks.map((c, i) => (
                  <p key={i}>{fixText(c, t)}</p>
                ))}
                {data.unlogged.length > 0 && (
                  <p>{t("f.unlogged", { n: data.unlogged.length, date: data.unlogged[0].date })}</p>
                )}
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3 border-b py-1 last:border-0">
      <span className="text-muted-foreground">{k}</span>
      <span className="num text-right font-medium">{v}</span>
    </div>
  )
}

function WateringCard({ id }: { id: string }) {
  const { lang } = useStore()
  const { t } = useT()
  const [d, setD] = useState<WateringDetail | null>(null)
  const [err, setErr] = useState("")
  useEffect(() => {
    setD(null)
    setErr("")
    api<WateringDetail>(`/watering/${encodeURIComponent(id)}?lang=${lang}`).then(setD).catch((e) => setErr(String(e)))
  }, [id, lang])
  const win = useMemo(() => {
    if (!d?.window) return []
    const m = new Map<string, Record<string, number | string>>()
    for (const [depth, pts] of Object.entries(d.window))
      for (const [t, v] of pts) {
        const row = m.get(t) ?? { t }
        row[depth] = v
        m.set(t, row)
      }
    return [...m.values()].sort((a, b) => String(a.t).localeCompare(String(b.t)))
  }, [d])
  if (err) return <Empty>{err}</Empty>
  if (!d) return <Empty>{t("w.reading")}</Empty>
  const depths = Object.keys(d.window ?? {})
  return (
    <Card className="border-2" style={{ borderColor: VERDICT_COLOR[d.verdict] }}>
      <CardHeader>
        <div className="flex flex-wrap items-center gap-2">
          <VerdictChip v={d.verdict} className="text-sm" />
          <span className="num text-sm text-muted-foreground">
            {t("field", { label: d.field_label ?? d.field })} · {d.date}
            {d.time ? ` ${d.time}` : ""} {d.m3 !== null ? `· ${fmt(d.m3, 1)} m³` : ""}
          </span>
        </div>
        <CardTitle className="mt-2 text-lg leading-snug font-medium">{d.words.text}</CardTitle>
        <CardDescription>
          {d.resolution === "hourly" ? t("w.hourly") : t("w.daily")} {d.words.source === "model" ? t("w.model") : t("w.template")}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 lg:grid-cols-2">
        <div className="overflow-x-auto">
          {d.evidence[0]?.unit === "cbar" ? (
            <table className="w-full text-sm">
              <thead className="text-xs text-muted-foreground">
                <tr className="border-b text-left">
                  <th className="py-1">{t("chart.tension")}</th>
                  <th>{t("th.before")}</th>
                  <th>{t("th.lowestAfter")}</th>
                  <th>{t("th.fellBy")}</th>
                  <th>{t("th.wetAt")}</th>
                  <th>{t("th.dryAt")}</th>
                </tr>
              </thead>
              <tbody className="num">
                {d.evidence.map((e) => (
                  <tr key={e.depth} className="border-b font-semibold last:border-0">
                    <td className="py-1">{t("th.rootZone")}</td>
                    <td>{fmt(e.before, 1)}</td>
                    <td>{fmt(e.peak, 1)}</td>
                    <td>{fmt(e.rise, 1)}</td>
                    <td>≤ {fmt(e.full)}</td>
                    <td>≥ {fmt(e.refill)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
          <table className="w-full text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b text-left">
                <th className="py-1">{t("th.depth")}</th>
                <th>{t("th.before")}</th>
                <th>{t("th.peakAfter")}</th>
                <th>{t("th.rise")}</th>
                <th>{t("th.full")}</th>
                <th>{t("th.refill")}</th>
              </tr>
            </thead>
            <tbody className="num">
              {d.evidence.map((e) => (
                <tr key={e.depth} className={"border-b last:border-0 " + (e.depth === d.root_depth ? "font-semibold" : "")}>
                  <td className="py-1">{e.depth}{e.depth === d.root_depth ? t("th.roots") : ""}</td>
                  <td>{fmt(e.before, 1)}%</td>
                  <td>{fmt(e.peak, 1)}%</td>
                  <td>{e.rise === null ? "—" : `${e.rise > 0 ? "+" : ""}${fmt(e.rise, 1)}`}</td>
                  <td>{fmt(e.full, 1)}%</td>
                  <td>{fmt(e.refill, 1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
          )}
          <p className="mt-2 text-xs text-muted-foreground">
            {t("w.rain", { rain: d.rain_mm === null ? t("w.noRain") : `${fmt(d.rain_mm, 1)} mm` })}
            {d.rain_mm !== null && d.rain_source
              ? d.rain_town ? t("w.rainPublic", { town: d.rain_town }) : t("w.rainGauge")
              : ""}
            {d.suggestion_m3 ? t("w.suggest", { m3: fmt(d.suggestion_m3) }) : ""}
          </p>
        </div>
        {win.length > 0 && (
          <div className="h-48">
            <ResponsiveContainer>
              <LineChart data={win} margin={{ left: -16, right: 8, top: 8 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="t" tick={{ fontSize: 10 }} tickFormatter={(t: string) => t.slice(5, 16).replace("T", " ")} minTickGap={30} />
                <YAxis tick={{ fontSize: 10 }} reversed={d.evidence[0]?.unit === "cbar"} domain={["auto", "auto"]} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                {d.window_start && <ReferenceLine x={win.find((r) => String(r.t) >= d.window_start!)?.t as string} stroke={VERDICT_COLOR[d.verdict]} strokeWidth={2} />}
                {depths.map((dep, i) => (
                  <Line key={dep} type="monotone" dataKey={dep} name={dep} stroke={DEPTH_COLORS[i % DEPTH_COLORS.length]} dot={false} connectNulls />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
