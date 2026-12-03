import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty, VerdictChip } from "@/components/verdict"
import { fmt, useStore, VERDICT_COLOR, VERDICT_ORDER, type FixItem } from "@/lib/api"
import { useT } from "@/lib/i18n"
import { href } from "@/lib/router"

export function NotReady() {
  const { status, statusError } = useStore()
  const { t } = useT()
  if (statusError) return <Empty>{t("nr.unreachable", { err: statusError })}</Empty>
  if (!status) return <Empty>{t("nr.connecting")}</Empty>
  const configured = Object.entries(status.configured)
  return (
    <Card>
      <CardHeader>
        <CardTitle>{status.status === "loading" ? t("nr.loading") : t("nr.none")}</CardTitle>
        <CardDescription>
          {status.status === "error" || status.status === "unconfigured" ? status.error : t("nr.needs")}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-2 text-sm">
        {configured.map(([k, ok]) => {
          const rep = status.sources[k]
          return (
            <div key={k} className="flex items-center justify-between rounded-md border px-3 py-2">
              <span className="font-medium">{t(`ds.${k}`)}</span>
              <span className="text-muted-foreground">
                {!ok ? t("src.notConfigured") : rep ? (rep.ok ? t("src.records", { n: rep.rows }) : rep.error) : t("src.waiting")}
              </span>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}

type T = ReturnType<typeof useT>["t"]

export function fixText(f: FixItem, t: T): string {
  const base = fixBase(f, t)
  // data-based next step for repeated "no sign in the soil", per field-season
  if (f.kind === "repeated_no_trace" && (f.hint === "sensor_works" || f.hint === "check_sensor_first"))
    return `${base} ${t(`fix.hint.${f.hint}`)}`
  return base
}

function fixBase(f: FixItem, t: T): string {
  return t(`fix.${f.kind}`, {
    count: f.count ?? 0,
    year: String(f.year ?? ""),
    m3: fmt(f.m3),
    depth: f.depth ?? "",
    value: fmt(f.value, 1),
    hours: fmt(f.hours),
    from: f.from?.slice(0, 10) ?? "",
    share: fmt(f.share),
  })
}

export function OverviewPage() {
  const { status, overview } = useStore()
  const { t, tn } = useT()
  if (status?.status !== "ready" || !overview) return <NotReady />
  const o = overview.overview
  const total = Math.max(1, o.waterings_logged)
  const n = (x: number | null | undefined, cls = "") => <span className={"num " + cls}>{fmt(x)}</span>
  return (
    <div className="grid gap-4">
      <Card className="bg-primary text-primary-foreground">
        <CardContent className="py-6">
          <p className="text-sm opacity-70">{t("ov.kicker", { years: o.years ? `${o.years[0]}–${o.years[1]}` : "" })}</p>
          <p className="mt-2 text-2xl leading-snug font-semibold md:text-3xl">
            {tn("ov.headline", {
              judged: n(o.waterings_judged),
              fields: n(o.fields_judged),
              roots: n(o.counts.reached_roots, "text-green-300"),
            })}
          </p>
          <p className="mt-2 text-sm opacity-70">
            {t("ov.sub", {
              notNeeded: fmt(o.counts.not_needed),
              noTrace: fmt(o.counts.no_trace),
              m3: fmt(o.m3_no_sign),
              unjudged: fmt(o.waterings_logged - o.waterings_judged),
            })}
          </p>
          {o.unjudged && o.unjudged.total > 0 && (
            <p className="mt-1 text-sm opacity-70">
              {t("ov.unjudged", {
                total: o.unjudged.total,
                noSensor: o.unjudged.no_sensor_on_field,
                noReadings: o.unjudged.no_readings,
                atLimit: o.unjudged.sensor_at_limit,
                other: o.unjudged.other > 0 ? t("ov.unjudgedOther", { n: o.unjudged.other }) : "",
              })}
            </p>
          )}
          {o.refine && o.refine.status === "running" && (
            <p className="mt-2 text-xs opacity-70">
              {t("ov.refine", { done: fmt(o.refine.done), total: fmt(o.refine.total), changed: fmt(o.refine.changed) })}
            </p>
          )}
        </CardContent>
      </Card>

      {o.budget && o.budget.seasons > 0 && (
        <Card>
          <CardHeader>
            <CardDescription>{t("ov.budgetKicker")}</CardDescription>
            <CardTitle className="text-xl leading-snug">
              {tn("ov.budgetTitle", { over: n(o.budget.over_10), seasons: n(o.budget.seasons) })}
            </CardTitle>
            <CardDescription>{t("ov.budgetNote", { alloc: fmt(o.budget.allocated_m3), need: fmt(o.budget.need_m3) })}</CardDescription>
          </CardHeader>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-4">
        {(
          [
            ["ov.logged", o.waterings_logged],
            ["ov.judged", o.waterings_judged],
            ["ov.fieldsJudged", o.fields_judged],
            ["ov.readings", o.readings],
          ] as const
        ).map(([k, v]) => (
          <Card key={k}>
            <CardHeader>
              <CardDescription>{t(k)}</CardDescription>
              <CardTitle className="num text-2xl">{fmt(v)}</CardTitle>
            </CardHeader>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader>
            <CardTitle>{t("ov.every")}</CardTitle>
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
                  <VerdictChip v={k} />
                  <span className="num text-sm font-medium">{fmt(o.counts[k])}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>{t("ov.checkFirst")}</CardTitle>
            <CardDescription>{t("ov.checkFirstDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            {o.worst && o.worst.no_trace > 0 ? (
              <a href={href({ page: "fields", field: o.worst.field })} className="block rounded-lg border p-4 transition hover:bg-accent">
                <div className="text-xs text-muted-foreground">
                  {t("field", { label: o.worst.label ?? o.worst.field })} · {o.worst.year}
                </div>
                <div className="mt-1 text-lg font-semibold">{t("ov.worstTitle", { n: o.worst.no_trace })}</div>
                <div className="text-sm text-muted-foreground">{t("ov.worstText", { m3: fmt(o.worst.m3_no_sign) })}</div>
              </a>
            ) : (
              <Empty>{t("ov.noWorst")}</Empty>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{t("ov.fixTitle")}</CardTitle>
          <CardDescription>{t("ov.fixDesc")}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2">
          {overview.fix.length === 0 && <Empty>{t("ov.fixEmpty")}</Empty>}
          {overview.fix.map((f, i) => (
            <a
              key={i}
              href={href({ page: "fields", field: f.field })}
              className="flex items-start gap-3 rounded-md border px-3 py-2 text-sm hover:bg-accent"
            >
              <span className="mt-0.5 shrink-0 rounded bg-muted px-1.5 py-0.5 text-xs font-medium">
                {t("field", { label: f.label ?? f.field })}
              </span>
              <span>{fixText(f, t)}</span>
            </a>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
