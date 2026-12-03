import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { create } from "zustand"
import { ArrowUp, CircleAlert, CloudRain, Droplet, Droplets, Scale, SquarePen, Sprout } from "lucide-react"
import { api, useStore } from "@/lib/api"
import { useT } from "@/lib/i18n"
import { cn } from "@/lib/utils"
import { href } from "@/lib/router"
import { NotReady } from "./overview"

interface Answer {
  text: string | null
  source: "model" | "rejected" | "unavailable"
  note?: string
  unsupported_numbers?: number[]
  error?: string
}

interface Turn {
  q: string
  a: Answer | null // null while waiting
}

/** The conversation lives outside the page so it survives navigation and reloads. */
const KEY = "soak.chat"
const loadTurns = (): Turn[] => {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]") as Turn[]
    return Array.isArray(v) ? v.filter((x) => x && x.a) : [] // a pending question can't be resumed
  } catch {
    return []
  }
}
const useChat = create<{ turns: Turn[]; draft: string; setDraft: (d: string) => void; ask: (q: string, lang: string) => Promise<void>; clear: () => void }>(
  (set, get) => ({
    turns: loadTurns(),
    draft: "",
    setDraft: (draft) => set({ draft }),
    clear: () => set({ turns: [] }),
    ask: async (question, lang) => {
      if (!question || get().turns.some((x) => x.a === null)) return
      set({ draft: "", turns: [...get().turns, { q: question, a: null }] })
      let a: Answer
      try {
        a = await api<Answer>("/ask", { method: "POST", body: JSON.stringify({ question, lang }) })
      } catch (e) {
        a = { text: null, source: "unavailable", error: e instanceof Error ? e.message : String(e) }
      }
      const turns = get().turns
      let i = turns.length - 1
      while (i >= 0 && turns[i].a !== null) i--
      if (i >= 0) set({ turns: turns.map((x, j) => (j === i ? { ...x, a } : x)) })
    },
  }),
)
useChat.subscribe((s) => {
  try {
    localStorage.setItem(KEY, JSON.stringify(s.turns.filter((x) => x.a).slice(-40)))
  } catch {
    /* storage full or blocked: the chat still works for this visit */
  }
})

/** Ask page: ChatGPT-style centred empty state, then a chat column with the composer pinned at the bottom. */
export function AskPage() {
  const { status, lang, overview } = useStore()
  const { t } = useT()
  const { turns, draft: q, setDraft: setQ, clear } = useChat()
  const busy = turns.some((x) => x.a === null)
  const scroller = useRef<HTMLDivElement>(null)

  const first = useRef(true)
  useEffect(() => {
    const el = scroller.current
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: first.current ? "auto" : "smooth" })
    first.current = false
  }, [turns])

  if (status?.status !== "ready")
    return (
      <div className="p-4 md:p-6">
        <NotReady />
      </div>
    )

  const ask = (raw: string) => useChat.getState().ask(raw.trim(), lang)

  const latestYear = overview?.overview.years?.[1]
  const suggestions = [
    { icon: Droplet, text: t("ask.s1") },
    ...(latestYear ? [{ icon: CloudRain, text: t("ask.s2", { year: String(latestYear) }) }] : []),
    { icon: Sprout, text: t("ask.s3") },
    { icon: Scale, text: t("ask.s4") },
  ]

  const composer = <Composer value={q} onChange={setQ} onSend={() => ask(q)} disabled={busy} />

  if (turns.length === 0)
    return (
      <div className="flex h-full min-h-0 flex-col overflow-y-auto px-4">
        <div className="m-auto w-full max-w-3xl py-8 pb-[10vh]">
          <h2 className="mb-8 text-center text-2xl font-medium tracking-tight text-balance md:text-3xl">{t("ask.greeting")}</h2>
          {composer}
          <ul className="mt-6 divide-y divide-border/60 px-2">
            {suggestions.map((s) => (
              <li key={s.text}>
                <button
                  onClick={() => ask(s.text)}
                  className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                >
                  <s.icon className="size-4 shrink-0" />
                  <span>{s.text}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-6 text-center text-xs text-muted-foreground">{t("ask.footnote")}</p>
        </div>
      </div>
    )

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-4 pt-6 pb-4">
          <div className="flex justify-end">
            <button
              onClick={clear}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50"
            >
              <SquarePen className="size-3.5" />
              {t("ask.newChat")}
            </button>
          </div>
          {turns.map((turn, i) => (
            <div key={i} className="flex flex-col gap-6">
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-3xl bg-muted px-4 py-2.5 whitespace-pre-wrap">{turn.q}</div>
              </div>
              <div className="flex items-start gap-3">
                <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full border bg-background">
                  <Droplets className="size-3.5 text-primary" />
                </span>
                {turn.a === null ? <Typing label={t("ask.thinking")} /> : <AnswerText a={turn.a} />}
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl px-4 pt-2 pb-4">
        {composer}
        <p className="mt-2 text-center text-xs text-muted-foreground">{t("ask.footnote")}</p>
      </div>
    </div>
  )
}

/** Field names in an answer (PG12.1, A57.1, O5.1b) become links to that field's page. */
function Linked({ text }: { text: string }) {
  const { fields } = useStore()
  const byLabel = useMemo(() => {
    const m = new Map<string, string>()
    for (const f of fields ?? []) if (f.label && !m.has(f.label.toUpperCase())) m.set(f.label.toUpperCase(), f.field)
    return m
  }, [fields])
  if (!byLabel.size) return <>{text}</>
  const out: ReactNode[] = []
  const re = /\b([A-Za-z]{1,3}\d+(?:\.\d+)?[a-z]?)\b/g
  let last = 0
  for (const m of text.matchAll(re)) {
    const id = byLabel.get(m[1].toUpperCase())
    if (!id || m.index === undefined) continue
    out.push(text.slice(last, m.index))
    out.push(
      <a
        key={m.index}
        href={href({ page: "fields", field: id })}
        className="rounded px-0.5 font-medium text-primary underline decoration-primary/40 underline-offset-2 hover:decoration-primary"
      >
        {m[1]}
      </a>,
    )
    last = m.index + m[1].length
  }
  out.push(text.slice(last))
  return <>{out}</>
}

function AnswerText({ a }: { a: Answer }) {
  const { t } = useT()
  if (a.source === "model" && a.text)
    return (
      <p className="pt-0.5 leading-relaxed whitespace-pre-wrap">
        <Linked text={a.text} />
      </p>
    )
  const msg = a.error
    ? t("ask.error", { err: a.error })
    : a.source === "rejected"
      ? t("ask.rejected", { nums: (a.unsupported_numbers ?? []).join(", ") })
      : a.note?.startsWith("No language model")
        ? t("ask.noModel")
        : t("ask.unavailable")
  return (
    <p className="flex items-start gap-2 pt-0.5 leading-relaxed text-muted-foreground">
      <CircleAlert className="mt-1 size-4 shrink-0" />
      <span>{msg}</span>
    </p>
  )
}

function Typing({ label }: { label: string }) {
  return (
    <div className="flex h-7 items-center gap-1" role="status" aria-label={label}>
      {[0, 150, 300].map((d) => (
        <span key={d} className="size-2 animate-bounce rounded-full bg-muted-foreground/60" style={{ animationDelay: `${d}ms` }} />
      ))}
    </div>
  )
}

function Composer({
  value,
  onChange,
  onSend,
  disabled,
}: {
  value: string
  onChange: (v: string) => void
  onSend: () => void
  disabled: boolean
}) {
  const { t } = useT()
  const ref = useRef<HTMLTextAreaElement>(null)
  const [multi, setMulti] = useState(false)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = "auto"
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
    setMulti(el.scrollHeight > 40)
  }, [value])
  useEffect(() => {
    ref.current?.focus()
  }, [])
  const canSend = !disabled && value.trim().length > 0
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        if (canSend) onSend()
      }}
      onClick={() => ref.current?.focus()}
      className={cn(
        "flex w-full cursor-text items-end gap-2 border bg-muted/70 py-2 ps-5 pe-2 shadow-sm transition-[border-radius] focus-within:border-ring/60 dark:bg-muted",
        multi ? "rounded-3xl" : "rounded-full",
      )}
    >
      <textarea
        ref={ref}
        rows={1}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            if (canSend) onSend()
          }
        }}
        placeholder={t("ask.placeholder")}
        aria-label={t("ask.placeholder")}
        className="max-h-[200px] min-h-6 flex-1 resize-none self-center bg-transparent py-1.5 text-base leading-6 outline-none placeholder:text-muted-foreground"
      />
      <button
        type="submit"
        disabled={!canSend}
        aria-label={t("ask.send")}
        className="grid size-9 shrink-0 place-items-center rounded-full bg-primary text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-30"
      >
        <ArrowUp className="size-5" />
      </button>
    </form>
  )
}
