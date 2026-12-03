import { Droplets, Database, LayoutDashboard, MessageSquare, Sprout, ArrowLeft } from "lucide-react"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from "@/components/ui/sidebar"
import { href, type Route } from "@/lib/router"

const NAV: { page: Route["page"]; label: string; icon: typeof LayoutDashboard }[] = [
  { page: "overview", label: "Overview", icon: LayoutDashboard },
  { page: "fields", label: "Fields & waterings", icon: Droplets },
  { page: "seasons", label: "Season card", icon: Sprout },
  { page: "ask", label: "Ask", icon: MessageSquare },
  { page: "data", label: "Data & checks", icon: Database },
]

export function Logo({ className = "size-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="8" fill="#171717" />
      <path d="M16 6c-4 6-7 9.5-7 13a7 7 0 0 0 14 0c0-3.5-3-7-7-13z" fill="#4ade80" />
      <path d="M12 22c1 2 2.5 3 4 3" stroke="#171717" strokeWidth="1.6" fill="none" strokeLinecap="round" />
    </svg>
  )
}

export function AppSidebar({ route }: { route: Route }) {
  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" render={<a href="/" aria-label="Soak home page" />}>
              <Logo />
              <div className="grid flex-1 text-left leading-tight">
                <span className="truncate font-semibold">Soak</span>
                <span className="truncate text-xs text-muted-foreground">Did the watering work?</span>
              </div>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Greek pilot · DS2</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {NAV.map((n) => (
                <SidebarMenuItem key={n.page}>
                  <SidebarMenuButton
                    isActive={route.page === n.page}
                    tooltip={n.label}
                    render={<a href={href({ page: n.page } as Route)} />}
                  >
                    <n.icon />
                    <span>{n.label}</span>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton tooltip="Back to site" render={<a href="/" />}>
              <ArrowLeft />
              <span>Back to site</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
