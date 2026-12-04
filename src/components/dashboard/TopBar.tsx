import { Moon, Sun } from "lucide-react";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { setTheme, useTheme } from "@/lib/theme";
import { assetUrl, STATIC_DATA } from "@/lib/worldview/api";
import { DASHBOARD_TABS, useExplorerStore, type DashboardTab } from "@/lib/worldview/explorer";
import { STUDY_TOPICS, type StudyTopic } from "@/lib/worldview/stunting";

export { DASHBOARD_TABS, type DashboardTab };

type TopBarProps = {
  activeTab: DashboardTab;
  onTabChange: (tab: DashboardTab) => void;
};

export function TopBar({ activeTab, onTabChange }: TopBarProps) {
  const theme = useTheme();
  const topic = useExplorerStore((s) => s.topic);
  const setTopic = useExplorerStore((s) => s.setTopic);
  const current = STUDY_TOPICS.find((t) => t.id === topic) ?? STUDY_TOPICS[0];
  return (
    <header className="fixed inset-x-0 top-0 z-40 flex h-14 items-center justify-between border-b border-panel-border bg-background/80 px-5 backdrop-blur-xl">
      <div className="flex items-center gap-3">
        <img
          src={assetUrl("favicon.svg")}
          alt=""
          width={24}
          height={24}
          className="size-6 rounded-md"
        />
        <h1 className="max-lg:sr-only text-sm font-medium tracking-tight whitespace-nowrap text-foreground">
          Pluralistic Worldview Explorer
        </h1>
      </div>

      <div className="flex items-center">
        <Select value={topic} onValueChange={(v) => setTopic(v as StudyTopic)}>
          <SelectTrigger
            aria-label="Use case"
            title="Which use case the data views show; personas are shared"
            className="mr-3 h-8 w-auto gap-1.5 rounded-full border-panel-border bg-transparent px-3.5 text-xs font-medium text-foreground shadow-none"
          >
            <span className="label-micro border-r border-panel-border pr-2 max-xl:hidden!">
              Use case
            </span>
            <SelectValue>
              <span className="hidden xl:inline">{current.label}</span>
              <span className="xl:hidden">{current.short}</span>
            </SelectValue>
          </SelectTrigger>
          <SelectContent align="start" className="w-80">
            {STUDY_TOPICS.map((t) => (
              <SelectItem key={t.id} value={t.id} className="items-start py-2.5">
                <span className="block text-[13px] font-medium">{t.label}</span>
                <span className="mt-1 inline-block rounded-full bg-primary/15 px-2 py-0.5 text-[10.5px] font-medium text-primary">
                  {t.sdg}
                </span>
                <span className="mt-1 block text-[11.5px] leading-snug text-muted-foreground">
                  {t.detail}
                </span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <nav aria-label="Dashboard sections" className="flex items-center gap-1">
          {DASHBOARD_TABS.filter((tab) => !(STATIC_DATA && tab === "History")).map((tab) => {
            const isActive = tab === activeTab;
            return (
              <button
                key={tab}
                type="button"
                aria-current={isActive ? "page" : undefined}
                onClick={() => onTabChange(tab)}
                className={
                  "rounded-full px-3.5 py-1.5 text-xs font-medium whitespace-nowrap transition-colors " +
                  (isActive
                    ? "bg-secondary text-foreground"
                    : "text-muted-foreground hover:text-foreground")
                }
              >
                {tab}
              </button>
            );
          })}
        </nav>

        <button
          type="button"
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
          title={theme === "dark" ? "Light theme" : "Dark theme"}
          className="ml-2 inline-flex size-8 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
        >
          {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </button>
      </div>
    </header>
  );
}
