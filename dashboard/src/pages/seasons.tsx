import { useMemo, useState } from "react"
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty } from "@/components/verdict"
import { fmt, useStore } from "@/lib/api"
import { href } from "@/lib/router"
import { NotReady } from "./overview"
import { useT } from "@/lib/i18n"

export function SeasonsPage() {
  const { status, seasons } = useStore()
  const { t, crop } = useT()
  const years = useMemo(() => [...new Set((seasons ?? []).map((s) => s.year))].sort(), [seasons])
  const [year, setYear] = useState<number | null>(null)
  const y = year ?? years.at(-1) ?? null
  const rows = useMemo(
    () =>
      (seasons ?? [])
        .filter((s) => s.year === y && ((s.m3_total ?? 0) > 0 || s.budget?.allocated_m3))
        .sort((a, b) => (b.budget?.over_pct ?? -1e9) - (a.budget?.over_pct ?? -1e9)),
    [seasons, y],
  )
  if (status?.status !== "ready" || !seasons) return <NotReady />
  const points = rows.filter((r) => r.m3_per_stremma !== null && r.yield_per_stremma_kg !== null)
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>{t("sn.title")}</CardTitle>
              <CardDescription>{t("sn.desc")}</CardDescription>
            </div>
            <div className="flex flex-wrap gap-1">
              {years.map((yy) => (
                <button
                  key={yy}
                  onClick={() => setYear(yy)}
                  className={"rounded-md border px-2 py-1 text-xs " + (yy === y ? "bg-primary text-primary-foreground" : "hover:bg-accent")}
                >
                  {yy}
                </button>
              ))}
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {points.length ? (
            <div className="h-72">
              <ResponsiveContainer>
                <ScatterChart margin={{ left: 0, right: 16, top: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis type="number" dataKey="m3_per_stremma" name={t("sn.water")} unit={` m³/${t("sn.str")}`} tick={{ fontSize: 11 }} />
                  <YAxis type="number" dataKey="yield_per_stremma_kg" name={t("sn.yield")} unit={` kg/${t("sn.str")}`} tick={{ fontSize: 11 }} />
                  <ZAxis type="number" dataKey="m3_no_sign_or_not_needed" range={[40, 400]} name={t("sn.didNothing")} />
                  <Tooltip
                    contentStyle={{ fontSize: 12 }}
                    formatter={(v: unknown, n: unknown) => [fmt(Number(v), 1), String(n)]}
                    labelFormatter={() => ""}
                  />
                  <Scatter data={points} fill="#2563eb" fillOpacity={0.6} />
                </ScatterChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <Empty>{t("sn.empty")}</Empty>
          )}
          <p className="mt-2 text-xs text-muted-foreground">{t("sn.dots")}</p>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>{t("s.title", { year: String(y ?? "") })}</CardTitle>
          <CardDescription>{t("sn.sorted")}</CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b text-left">
                <th className="py-2">{t("th.field")}</th>
                <th>{t("th.crop")}</th>
                <th className="text-right">{t("th.waterings")}</th>
                <th className="text-right">{t("th.water")}</th>
                <th className="text-right">{t("th.need")}</th>
                <th className="text-right">{t("th.over")}</th>
                <th className="text-right">{t("th.wasted")}</th>
                <th className="text-right">m³ / {t("sn.str")}</th>
                <th className="text-right">kg / {t("sn.str")}</th>
                <th className="text-right">kg / m³</th>
                <th className="text-right">{t("th.rank")}</th>
              </tr>
            </thead>
            <tbody className="num">
              {rows.slice(0, 200).map((r) => (
                <tr key={r.field} className="border-b last:border-0 hover:bg-accent">
                  <td className="py-1.5">
                    <a className="underline-offset-2 hover:underline" href={href({ page: "fields", field: r.field })}>
                      {r.label ?? r.field}
                    </a>
                  </td>
                  <td>{crop(r.crop) || "—"}</td>
                  <td className="text-right">{r.waterings}</td>
                  <td className="text-right">{fmt(r.m3_total)}</td>
                  <td className="text-right">{fmt(r.budget?.need_m3)}</td>
                  <td className={"text-right font-medium " + ((r.budget?.over_pct ?? 0) > 10 ? "text-red-600" : "")}>
                    {r.budget?.over_pct == null ? "—" : `${r.budget.over_pct > 0 ? "+" : ""}${fmt(r.budget.over_pct)}%`}
                  </td>
                  <td className="text-right">{fmt(r.m3_no_sign_or_not_needed)}</td>
                  <td className="text-right">{fmt(r.m3_per_stremma, 1)}</td>
                  <td className="text-right">{fmt(r.yield_per_stremma_kg)}</td>
                  <td className="text-right">{fmt(r.kg_per_m3, 2)}</td>
                  <td className="text-right">{r.peer_rank ? `${r.peer_rank}/${r.peer_count}` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  )
}
