import { useState } from "react"
import { Send } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { Empty } from "@/components/verdict"
import { api, useStore } from "@/lib/api"
import { NotReady } from "./overview"

const EXAMPLES = [
  "Which field had the most waterings that left no trace?",
  "How much water did nothing measurable in 2024?",
  "Which crop gets the most harvest per m³ of water?",
  "Πόσο νερό δεν χρειαζόταν το 2025;",
]

interface Answer {
  text: string | null
  source: "model" | "rejected" | "unavailable"
  note?: string
  unsupported_numbers?: number[]
}

export function AskPage() {
  const { status, lang } = useStore()
  const [q, setQ] = useState("")
  const [busy, setBusy] = useState(false)
  const [history, setHistory] = useState<{ q: string; a: Answer }[]>([])
  if (status?.status !== "ready") return <NotReady />
  const ask = async (question: string) => {
    if (!question.trim()) return
    setBusy(true)
    try {
      const a = await api<Answer>("/ask", { method: "POST", body: JSON.stringify({ question, lang }) })
      setHistory((h) => [{ q: question, a }, ...h])
      setQ("")
    } catch (e) {
      setHistory((h) => [{ q: question, a: { text: null, source: "unavailable", note: String(e) } }, ...h])
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Ask about the waterings</CardTitle>
          <CardDescription>Answers come only from Soak's computed verdicts and season cards. Any number not in them is rejected.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3">
          <Textarea
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="e.g. Which field wasted the most water in July?"
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault()
                ask(q)
              }
            }}
          />
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={() => ask(q)} disabled={busy || !q.trim()}>
              <Send /> {busy ? "Thinking…" : "Ask"}
            </Button>
            {EXAMPLES.map((e) => (
              <button key={e} onClick={() => ask(e)} disabled={busy} className="rounded-full border px-3 py-1 text-xs hover:bg-accent">
                {e}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>
      {history.length === 0 && <Empty>Ask a question, or tap one of the examples.</Empty>}
      {history.map((h, i) => (
        <Card key={i}>
          <CardHeader>
            <CardDescription>{h.q}</CardDescription>
            <CardTitle className="text-base leading-relaxed font-normal">
              {h.a.text ??
                (h.a.source === "rejected"
                  ? `The model's answer used numbers that aren't in the data (${(h.a.unsupported_numbers ?? []).join(", ")}), so Soak held it back.`
                  : h.a.note || "The language model is unavailable right now. The verdicts and season card still work.")}
            </CardTitle>
          </CardHeader>
        </Card>
      ))}
    </div>
  )
}
