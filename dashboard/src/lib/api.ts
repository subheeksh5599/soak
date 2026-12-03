import { create } from "zustand"

export type Lang = "el" | "sl" | "ro" | "en"
export const LANGS: { value: Lang; label: string }[] = [
  { value: "en", label: "English" },
  { value: "el", label: "Ελληνικά" },
  { value: "sl", label: "Slovenščina" },
  { value: "ro", label: "Română" },
]

export type VerdictKey = "reached_roots" | "not_needed" | "shallow" | "too_deep" | "no_trace" | "no_sensor"
export const VERDICT_ORDER: VerdictKey[] = ["reached_roots", "not_needed", "shallow", "too_deep", "no_trace", "no_sensor"]
export const VERDICT_COLOR: Record<VerdictKey, string> = {
  reached_roots: "var(--v-roots)",
  not_needed: "var(--v-notneeded)",
  shallow: "var(--v-shallow)",
  too_deep: "var(--v-deep)",
  no_trace: "var(--v-notrace)",
  no_sensor: "var(--v-nosensor)",
}

export interface SourceReport {
  dataset: string
  endpoint: string
  ok: boolean
  rows: number
  pages: number
  total_reported: number | null
  seconds: number
  error: string
  truncated: boolean
  sample?: Record<string, unknown>[]
}

export interface Refine {
  status: string
  done: number
  total: number
  changed: number
  errors: number
}

export interface Status {
  refine?: Refine
  status: "idle" | "loading" | "ready" | "error" | "unconfigured"
  error: string
  loaded_at: number | null
  sources: Record<string, SourceReport>
  configured: Record<string, boolean>
  rules: Record<string, string | number | Record<string, number>> & { tension?: Record<string, number> }
  writer: { enabled: boolean; model: string | null; calls: number; accepted: number; rejected: number; errors: number }
}

export interface Evidence {
  depth: string
  unit?: "cbar"
  before: number | null
  peak: number | null
  rise: number | null
  full: number | null
  refill: number | null
}

export interface Verdict {
  id: string
  field: string
  ts: string
  date: string
  time: string | null
  year: number
  m3: number | null
  verdict: VerdictKey
  reason: string
  root_depth: string | null
  evidence: Evidence[]
  rain_mm: number | null
  rain_source?: string | null
  rain_town?: string | null
  ref: string
  suggestion_m3: number | null
  resolution?: "daily" | "hourly"
  field_label?: string
  label?: string
  sentence?: string
}

export interface Season {
  field: string
  year: number
  waterings: number
  m3_total: number | null
  m3_no_sign_or_not_needed: number | null
  counts: Record<VerdictKey, number>
  crop: string | null
  area_stremma: number | null
  yield_per_stremma_kg: number | null
  yield_kg: number | null
  m3_per_stremma: number | null
  kg_per_m3: number | null
  peer_rank?: number
  peer_count?: number
  peer_median_kg_per_m3?: number
  label?: string
  budget?: {
    status: string
    reason: string | null
    etc_mm: number | null
    eff_rain_mm: number | null
    rain_mm: number | null
    efficiency: number | null
    allocated_m3: number | null
    need_m3: number | null
    over_pct: number | null
    area_flag: boolean
  } | null
}

export interface FixItem {
  field: string
  kind: "repeated_no_trace" | "stuck" | "out_of_range" | "gap" | "unlogged_water" | "at_limit"
  label?: string
  share?: number
  year?: number
  count?: number
  m3?: number
  dates?: string[]
  hint?: "sensor_works" | "check_sensor_first" | "unknown"
  roots_same_season?: number
  depth?: string
  value?: number
  hours?: number
  from?: string
  to?: string
}

export interface Overview {
  waterings_logged: number
  waterings_judged: number
  fields: number
  fields_judged: number
  years: [number, number] | null
  no_sign_or_not_needed_count: number
  m3_no_sign: number | null
  m3_no_sign_or_not_needed: number | null
  m3_judged: number | null
  counts: Record<VerdictKey, number>
  worst: { field: string; label?: string; year: number; no_trace: number; m3_no_sign: number | null } | null
  unjudged?: { total: number; no_sensor_on_field: number; no_readings: number; sensor_at_limit: number; other: number }
  budget?: { seasons: number; over_10: number; allocated_m3: number; need_m3: number }
  refine?: Refine
  readings: number
  sensor_fields: number
  duplicates: number
}

export interface FieldRow {
  field: string
  label: string
  crop: string | null
  has_sensor: boolean
  waterings: number
  judged: number
  wasted_m3: number
  no_trace: number
  years: number[]
  depths: string[]
  has_rain: boolean
}

export interface FieldAdvice {
  field: string
  label: string
  year: number
  text: string
  sentences: string[]
  source: string
  facts: Record<string, unknown>
}

export interface FieldDetail {
  field: string
  label: string
  crop: string | null
  crop_local: string | null
  verdicts: Verdict[]
  seasons: Season[]
  series: { depths: Record<string, [string, number][]>; rain: [string, number][]; points: Record<string, Record<string, number>>; unit?: "cbar" }
  checks: FixItem[]
  unlogged: { field: string; date: string; rise: number; depth: string }[]
}

export interface WateringDetail extends Verdict {
  crop?: string | null
  words: { text: string; source: "model" | "template"; template?: string; rejected?: string; unsupported_numbers?: number[] }
  template: string
  window?: Record<string, [string, number][]>
  window_rain?: [string, number][]
  window_start?: string
}

export class ApiError extends Error {
  status: number
  detail: unknown
  constructor(status: number, detail: unknown) {
    super(`HTTP ${status}`)
    this.status = status
    this.detail = detail
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api${path}`, { headers: { "Content-Type": "application/json" }, ...init })
  const body = await r.json().catch(() => null)
  if (!r.ok) throw new ApiError(r.status, body?.detail ?? body)
  return body as T
}

interface Store {
  lang: Lang
  setLang: (l: Lang) => void
  status: Status | null
  statusError: string
  overview: { overview: Overview; labels: Record<VerdictKey, string>; fix: FixItem[] } | null
  fields: FieldRow[] | null
  seasons: Season[] | null
  refreshStatus: () => Promise<void>
  loadReady: () => Promise<void>
  reload: () => Promise<void>
}

function initialLang(): Lang {
  let saved: string | null = null
  try {
    saved = localStorage.getItem("soak.lang")
  } catch {
    saved = null
  }
  const lang: Lang = LANGS.some((l) => l.value === saved) ? (saved as Lang) : "en"
  document.documentElement.lang = lang
  return lang
}

export const useStore = create<Store>((set, get) => ({
  lang: initialLang(),
  setLang: (l) => {
    localStorage.setItem("soak.lang", l)
    document.documentElement.lang = l
    set({ lang: l })
    if (get().status?.status === "ready") get().loadReady().catch(() => {})
  },
  status: null,
  statusError: "",
  overview: null,
  fields: null,
  seasons: null,
  refreshStatus: async () => {
    try {
      const s = await api<Status>("/status")
      const was = get().status?.status
      set({ status: s, statusError: "" })
      if (s.status === "ready" && (was !== "ready" || !get().overview)) await get().loadReady()
    } catch (e) {
      set({ statusError: e instanceof Error ? e.message : String(e) })
    }
  },
  loadReady: async () => {
    const lang = get().lang
    const [overview, fields, seasons] = await Promise.all([
      api<Store["overview"]>(`/overview?lang=${lang}`),
      api<FieldRow[]>("/fields"),
      api<Season[]>("/seasons"),
    ])
    // A newer language switch may have started another load; keep only the latest.
    if (get().lang === lang) set({ overview, fields, seasons })
  },
  reload: async () => {
    await api("/refresh", { method: "POST" })
    set({ overview: null, fields: null, seasons: null })
    await get().refreshStatus()
  },
}))

let polling = false
export function startPolling() {
  if (polling) return
  polling = true
  const tick = async () => {
    await useStore.getState().refreshStatus()
    const st = useStore.getState().status?.status
    setTimeout(tick, st === "ready" ? 30000 : 2000)
  }
  tick()
}

export const fmt = (x: number | null | undefined, digits = 0) =>
  x === null || x === undefined || Number.isNaN(x)
    ? "—"
    : x.toLocaleString(NUM_LOCALE[useStore.getState().lang], { maximumFractionDigits: digits, minimumFractionDigits: 0 })

const NUM_LOCALE: Record<Lang, string> = { en: "en-US", el: "el-GR", sl: "sl-SI", ro: "ro-RO" }
