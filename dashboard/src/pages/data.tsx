import { useEffect, useState } from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty } from "@/components/verdict"
import { api, fmt, useStore, type SourceReport } from "@/lib/api"
import { NotReady } from "./overview"
import { useT } from "@/lib/i18n"

type T = ReturnType<typeof useT>["t"]

/** Rule values come from the backend in English ("10 cbar or less"); render them in the UI language. */
function ruleValue(v: string | number, t: T): string {
  if (typeof v === "number") return fmt(v, 2)
  if (/^Watermark soil water tension/.test(v)) return t("rv.sensor")
  return v.replace(/ or less\b/, ` ${t("rv.or_less")}`).replace(/ or more\b/, ` ${t("rv.or_more")}`).replace(/ and /, ` ${t("rv.and")} `)
}

export function DataPage() {
  const { status, overview } = useStore()
  const { t } = useT()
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
          <CardTitle>{t("d.title")}</CardTitle>
          <CardDescription>{t("d.desc")}</CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b text-left">
                <th className="py-2">{t("th.dataset")}</th>
                <th>{t("th.status")}</th>
                <th className="text-right">{t("th.records")}</th>
                <th className="text-right">{t("th.pages")}</th>
                <th className="text-right">{t("th.seconds")}</th>
                <th />
              </tr>
            </thead>
            <tbody className="num">
              {sources.map(([k, configured]) => {
                const r = status.sources[k]
                return (
                  <tr key={k} className="border-b last:border-0">
                    <td className="py-2 font-medium">{t(`ds.${k}`)}</td>
                    <td className={r && !r.ok ? "text-red-600" : ""}>
                      {!configured ? t("src.notConfigured") : !r ? t("src.waiting") : r.ok ? (r.truncated ? t("d.okLimit") : t("d.ok")) : r.error}
                    </td>
                    <td className="text-right">{r ? fmt(r.rows) : "—"}</td>
                    <td className="text-right">{r ? r.pages : "—"}</td>
                    <td className="text-right">{r ? fmt(r.seconds, 1) : "—"}</td>
                    <td className="text-right">
                      {r?.ok && (
                        <button onClick={() => setOpen(open === k ? null : k)} className="text-xs underline underline-offset-2">
                          {open === k ? t("d.hide") : t("d.raw")}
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
                {t("d.firstRecords", { name: t(`ds.${open}`) })}
                {raw?.endpoint ? ` · ${raw.endpoint}` : ""}
              </p>
              <pre className="num max-h-80 overflow-auto rounded-md bg-muted p-3 text-xs">
                {raw ? JSON.stringify(raw.sample, null, 2) : t("d.loading")}
              </pre>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t("d.rules")}</CardTitle>
            <CardDescription>{t("d.rulesDesc")}</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-1 text-sm">
            {Object.entries(status.rules).filter((e): e is [string, string | number] => typeof e[1] !== "object").map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b py-1 last:border-0">
                <span className="text-muted-foreground">{t(`rule.${k}`) === `rule.${k}` ? k.replaceAll("_", " ") : t(`rule.${k}`)}</span>
                <span className="num text-right font-medium">{ruleValue(v, t)}</span>
              </div>
            ))}
          </CardContent>
        </Card>
        {status.rules.tension && (
          <Card>
            <CardHeader>
              <CardTitle>{t("d.thresholds")}</CardTitle>
              <CardDescription>{t("d.thresholdsDesc")}</CardDescription>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left text-muted-foreground">
                    <th className="py-2">{t("th.threshold")}</th>
                    <th>{t("th.envVar")}</th>
                    <th className="text-right">{t("th.value")}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(status.rules.tension).map(([env, v]) => (
                    <tr key={env} className="border-b last:border-0">
                      <td className="py-1.5">{t(`thr.${env}`)}</td>
                      <td><code className="text-xs">{env}</code></td>
                      <td className="num text-right font-medium">{env === "SOAK_DROP_FRAC" ? `${fmt(v * 100, 0)}%` : env === "SOAK_AT_LIMIT_COUNT" ? fmt(v) : `${fmt(v, 1)} cbar`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        )}
        <Card>
          <CardHeader>
            <CardTitle>{t("d.coverage")}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-1 text-sm">
            {overview ? (
              <>
                <Line k={t("ov.logged")} v={fmt(overview.overview.waterings_logged)} />
                <Line k={t("d.withSoil")} v={fmt(overview.overview.waterings_judged)} />
                <Line k={t("d.fieldsLogged")} v={fmt(overview.overview.fields)} />
                <Line k={t("d.fieldsSensors")} v={fmt(overview.overview.sensor_fields)} />
                <Line k={t("d.dups")} v={fmt(overview.overview.duplicates)} />
                <Line
                  k={t("d.llm")}
                  v={status.writer.enabled ? t("d.llmOn", { model: status.writer.model ?? "", acc: status.writer.accepted, rej: status.writer.rejected }) : t("d.llmOff")}
                />
              </>
            ) : (
              <Empty>{t("d.loadsOnce")}</Empty>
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
