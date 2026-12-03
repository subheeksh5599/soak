import { useSyncExternalStore } from "react"

export type Route =
  | { page: "overview" }
  | { page: "fields"; field?: string; watering?: string }
  | { page: "seasons" }
  | { page: "data" }
  | { page: "ask" }

function parse(): Route {
  const h = decodeURIComponent(location.hash.replace(/^#\/?/, ""))
  const [page, a, b] = h.split("/")
  if (page === "fields") return { page, field: a || undefined, watering: b || undefined }
  if (page === "seasons" || page === "data" || page === "ask") return { page }
  return { page: "overview" }
}

function subscribe(cb: () => void) {
  window.addEventListener("hashchange", cb)
  return () => window.removeEventListener("hashchange", cb)
}

let cached = parse()
let key = location.hash
function snapshot() {
  if (location.hash !== key) {
    key = location.hash
    cached = parse()
  }
  return cached
}

export function useRoute(): Route {
  return useSyncExternalStore(subscribe, snapshot)
}

export function href(r: Route): string {
  if (r.page === "fields") {
    const parts = ["fields", r.field, r.watering].filter(Boolean).map((p) => encodeURIComponent(p as string))
    return "#/" + parts.join("/")
  }
  return "#/" + r.page
}

export function go(r: Route) {
  location.hash = href(r)
}
