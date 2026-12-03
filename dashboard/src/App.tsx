import { useEffect } from "react"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { AppSidebar } from "@/components/app-sidebar"
import { SiteHeader } from "@/components/site-header"
import { startPolling } from "@/lib/api"
import { useRoute } from "@/lib/router"
import { OverviewPage } from "@/pages/overview"
import { FieldsPage } from "@/pages/fields"
import { SeasonsPage } from "@/pages/seasons"
import { AskPage } from "@/pages/ask"
import { DataPage } from "@/pages/data"

export default function App() {
  const route = useRoute()
  useEffect(() => startPolling(), [])
  return (
    <SidebarProvider>
      <AppSidebar route={route} />
      <SidebarInset>
        <SiteHeader page={route.page} />
        <main
          className={
            route.page === "ask"
              ? "flex h-[calc(100svh-3.5rem)] w-full min-h-0 flex-col"
              : "mx-auto w-full max-w-7xl p-4 md:p-6"
          }
        >
          {route.page === "overview" && <OverviewPage />}
          {route.page === "fields" && <FieldsPage field={route.field} watering={route.watering} />}
          {route.page === "seasons" && <SeasonsPage />}
          {route.page === "ask" && <AskPage />}
          {route.page === "data" && <DataPage />}
        </main>
      </SidebarInset>
    </SidebarProvider>
  )
}
