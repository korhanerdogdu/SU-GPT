import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  IconAlert,
  IconCalendar,
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconChevronRight,
  IconClock,
  IconClose,
  IconCopy,
  IconDownload,
  IconExternal,
  IconPlus,
  IconReset,
  IconSearch,
  IconSpinner,
} from "@/components/icons";
import { EmptyState } from "@/components/ui/kit";
import { toast } from "sonner";
import AppShell from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import ConfirmDialog from "@/components/ui/confirm-dialog";
import { useAuth } from "@/contexts/AuthContext";
import { useLocale } from "@/contexts/LocaleContext";
import { useTheme } from "@/contexts/ThemeContext";
import { useMediaQuery } from "@/hooks/media";
import { useCourseCredits } from "@/lib/course-credits";
import { localizedWeekDays } from "@/localization/resources";
import {
  fetchScheduleCourseSections,
  fetchScheduleSections,
  getUserSchedule,
  saveUserSchedule,
  ScheduleConflictError,
} from "@/lib/api";
import {
  DEFAULT_SCHEDULE_TERM,
  MAX_TERM_SU_CREDITS,
  SCHEDULE_REPLACE_EVENT,
  createScheduleDocument,
  findScheduleConflicts,
  formatMeeting,
  humanizeScheduleTerm,
  loadLocalSchedule,
  meetingLocation,
  scheduleBundleId,
  scheduleComponentKind,
  scheduleCreditSummary,
  scheduleCrns,
  scheduleItemFromCatalog,
  shortRoom,
  storeLocalSchedule,
  uniqueCourseCount,
  type ScheduleCatalogSection,
  type ScheduleConflict,
  type ScheduleDay,
  type ScheduleDocument,
  type ScheduleItem,
  type ScheduleMeeting,
} from "@/lib/schedule";

const GRID_START = 8 * 60 + 40;
const GRID_END = 19 * 60 + 40;
const GRID_DURATION = GRID_END - GRID_START;

// Course blocks use the categorical palette from tokens.json (`--cat-0…5`): fixed fills that keep
// white text above 5.9:1 in both themes, so no per-theme pair is needed.
const CATEGORY_COUNT = 6;

const PANEL_OPEN_KEY = "advisu-schedule-panel-open";

/** True when focus is in a text field, where "[" must type a bracket rather than act. */
function isTypingTarget(target: EventTarget | null): boolean {
  const element = target as HTMLElement | null;
  if (!element) return false;
  return element.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName);
}

/** Renders the week as a phone lock-screen PNG (lib/lockscreen.ts, loaded on demand). */
async function exportLockScreen(
  schedule: ScheduleDocument,
  options: { theme: "light" | "dark"; locale: "tr" | "en"; tbaLabel: string },
) {
  const { downloadLockScreen } = await import("@/lib/lockscreen");
  const term = humanizeScheduleTerm(schedule.term, options.locale);
  await downloadLockScreen(schedule, {
    ...options,
    termLabel: term,
    fileName: `${options.locale === "tr" ? "advisu-ders-programi-kilit-ekrani" : "advisu-schedule-lock-screen"}-${schedule.term}.png`,
  });
}

type SyncState = "idle" | "saving" | "saved" | "offline";

interface GridEvent {
  key: string;
  item: ScheduleItem;
  meeting: ScheduleMeeting;
  room: string;
  start: number;
  end: number;
  lane: number;
  laneCount: number;
  conflict: boolean;
}

function minutes(value: string): number {
  const [hour, minute] = value.split(":").map(Number);
  return hour * 60 + minute;
}

function colourFor(code: string): string {
  let hash = 0;
  for (const character of code) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
  return `hsl(var(--cat-${hash % CATEGORY_COUNT}))`;
}

function catalogSchedule(section: ScheduleCatalogSection, locale: "tr" | "en", noTime: string): string {
  const item = scheduleItemFromCatalog(section);
  return item.meetings.length ? item.meetings.map((meeting) => formatMeeting(meeting, locale)).join(", ") : noTime;
}

function sectionGroup(section: string): string {
  return section.trim().match(/^[A-Za-z]+/)?.[0]?.toUpperCase() ?? "";
}

function groupsAreCompatible(primarySection: string, secondarySection: string): boolean {
  const primaryGroup = sectionGroup(primarySection);
  const secondaryGroup = sectionGroup(secondarySection);
  return !primaryGroup || !secondaryGroup || primaryGroup === secondaryGroup;
}

function meetingHasConflict(item: ScheduleItem, meeting: ScheduleMeeting, conflicts: ScheduleConflict[]): boolean {
  const start = minutes(meeting.start);
  const end = minutes(meeting.end);
  return conflicts.some((conflict) => (
    conflict.day === meeting.day
    && (conflict.firstId === item.id || conflict.secondId === item.id)
    && start < minutes(conflict.end)
    && end > minutes(conflict.start)
  ));
}

function layoutDay(items: ScheduleItem[], day: ScheduleDay, conflicts: ScheduleConflict[]): GridEvent[] {
  const events = items
    .flatMap((item) => item.meetings
      .filter((meeting) => meeting.day === day)
      .map((meeting, meetingIndex) => ({
        key: `${item.id}-${day}-${meetingIndex}-${meeting.start}`,
        item,
        meeting,
        room: shortRoom(meetingLocation(item, item.meetings.indexOf(meeting))),
        start: Math.max(minutes(meeting.start), GRID_START),
        end: Math.min(minutes(meeting.end), GRID_END),
        lane: 0,
        laneCount: 1,
        conflict: meetingHasConflict(item, meeting, conflicts),
      })))
    .filter((event) => event.end > event.start)
    .sort((first, second) => first.start - second.start || first.end - second.end);

  let cluster: GridEvent[] = [];
  let clusterEnd = -1;

  function placeCluster() {
    if (cluster.length === 0) return;
    const laneEnds: number[] = [];
    for (const event of cluster) {
      let lane = laneEnds.findIndex((end) => end <= event.start);
      if (lane === -1) lane = laneEnds.length;
      laneEnds[lane] = event.end;
      event.lane = lane;
    }
    for (const event of cluster) event.laneCount = laneEnds.length;
  }

  for (const event of events) {
    if (cluster.length > 0 && event.start >= clusterEnd) {
      placeCluster();
      cluster = [];
      clusterEnd = -1;
    }
    cluster.push(event);
    clusterEnd = Math.max(clusterEnd, event.end);
  }
  placeCluster();
  return events;
}

export default function SchedulePage() {
  const { user } = useAuth();
  const { locale, t } = useLocale();
  const { resolvedTheme } = useTheme();
  const weekDays = useMemo(() => localizedWeekDays(locale), [locale]);
  const initial = useMemo(
    () => loadLocalSchedule(user?.username) ?? createScheduleDocument(),
    [user?.username],
  );
  const [schedule, setSchedule] = useState<ScheduleDocument>(initial);
  // Saves are serialized: one request in flight, the newest edit queued behind it, each sent with
  // the revision the previous save returned. Parallel saves with the same revision used to 409.
  const revisionRef = useRef(0);
  const savingRef = useRef(false);
  const queuedRef = useRef<ScheduleDocument | null>(null);
  const [syncState, setSyncState] = useState<SyncState>("idle");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<ScheduleCatalogSection[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [expandedCourse, setExpandedCourse] = useState<string | null>(null);
  const [focusedCourse, setFocusedCourse] = useState<string | null>(null);
  const [dayFilters, setDayFilters] = useState<ScheduleDay[]>([]);
  const [copied, setCopied] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  // Phones show one pane at a time; from `lg` up both are visible and the course panel can be
  // collapsed to a narrow strip (remembered). Its toggle sits at the same spot in both states.
  const [mobilePane, setMobilePane] = useState<"pick" | "week">("pick");
  const isDesktop = useMediaQuery("(min-width: 1024px)");
  // Phones get a day-by-day list: five columns cannot show section, room and time legibly there.
  const isPhone = useMediaQuery("(max-width: 639px)");
  const [exporting, setExporting] = useState(false);
  const [panelOpen, setPanelOpen] = useState(() => localStorage.getItem(PANEL_OPEN_KEY) !== "false");
  const panelCollapsed = isDesktop && !panelOpen;
  const togglePanel = useCallback(() => {
    setPanelOpen((open) => {
      localStorage.setItem(PANEL_OPEN_KEY, String(!open));
      return !open;
    });
  }, []);
  const hydrated = useRef(false);
  const focusRequest = useRef(0);
  const courseRefs = useRef(new Map<string, HTMLLIElement>());

  const conflicts = useMemo(() => findScheduleConflicts(schedule.items), [schedule.items]);
  const crns = useMemo(() => scheduleCrns(schedule.items), [schedule.items]);
  const courseCodes = useMemo(() => schedule.items.map((item) => item.courseCode), [schedule.items]);
  const { credits, ready: creditsReady } = useCourseCredits(courseCodes);
  const creditSummary = useMemo(() => scheduleCreditSummary(schedule.items, credits), [credits, schedule.items]);
  const tbaItems = useMemo(
    () => schedule.items.filter((item) => item.meetings.length === 0),
    [schedule.items],
  );
  const visibleResults = useMemo(
    () => results.filter((section) => (
      dayFilters.length === 0
      || section.meetings?.some((meeting) => meeting.day_codes?.some((day) => dayFilters.includes(day as ScheduleDay)))
    )),
    [dayFilters, results],
  );
  const groupedResults = useMemo(() => {
    const groups = new Map<string, { courseId: string; title: string; sections: ScheduleCatalogSection[] }>();
    for (const section of visibleResults) {
      const key = section.course_id;
      const existing = groups.get(key);
      if (existing) existing.sections.push(section);
      else groups.set(key, { courseId: key, title: section.title || section.section_title || t("common.unknownCourseTitle"), sections: [section] });
    }
    return [...groups.values()];
  }, [t, visibleResults]);

  const persist = useCallback(
    async (next: ScheduleDocument) => {
      storeLocalSchedule(user?.username, next);
      if (!user?.username) return;
      if (savingRef.current) {
        queuedRef.current = next;
        return;
      }
      savingRef.current = true;
      setSyncState("saving");
      let pending: ScheduleDocument | null = next;
      try {
        while (pending) {
          const document: ScheduleDocument = pending;
          pending = null;
          try {
            const saved = await saveUserSchedule(user.username, document, revisionRef.current);
            revisionRef.current = saved.revision;
            setSyncState("saved");
          } catch (error) {
            if (error instanceof ScheduleConflictError) {
              // Someone else (usually the chat) saved a newer schedule. Show that one rather than
              // overwrite it, and say so; the student can redo the edit on top of it.
              revisionRef.current = error.current.revision;
              queuedRef.current = null;
              if (error.current.schedule) {
                setSchedule(error.current.schedule);
                storeLocalSchedule(user.username, error.current.schedule);
              }
              setSyncState("saved");
              toast.info(t("schedule.updatedElsewhere"));
            } else {
              setSyncState("offline");
            }
          }
          pending = queuedRef.current;
          queuedRef.current = null;
          if (pending) setSyncState("saving");
        }
      } finally {
        savingRef.current = false;
      }
    },
    [t, user?.username],
  );

  const replaceItems = useCallback(
    (items: ScheduleItem[], message?: string) => {
      const next = createScheduleDocument(items, {
        term: schedule.term,
        termLabel: schedule.termLabel,
        source: "manual",
      });
      setSchedule(next);
      void persist(next);
      if (message) toast.success(message);
    },
    [persist, schedule.term, schedule.termLabel],
  );

  useEffect(() => {
    if (!user?.username || hydrated.current) return;
    hydrated.current = true;
    let cancelled = false;
    void getUserSchedule(user.username)
      .then((remote) => {
        if (cancelled) return;
        revisionRef.current = remote.revision;
        if (!remote.schedule) {
          if (initial.items.length > 0) void persist(initial);
          return;
        }
        const localTime = new Date(initial.updatedAt).getTime();
        const remoteTime = new Date(remote.schedule.updatedAt).getTime();
        const chosen = remoteTime >= localTime ? remote.schedule : initial;
        setSchedule(chosen);
        storeLocalSchedule(user.username, chosen);
        if (chosen === initial && initial.items.length > 0) void persist(initial);
        else setSyncState("saved");
      })
      .catch(() => setSyncState(initial.items.length ? "offline" : "idle"));
    return () => {
      cancelled = true;
    };
  }, [initial, persist, user?.username]);

  // Keyboard shortcut "[" (outside text fields) collapses/expands the course panel on desktop.
  useEffect(() => {
    if (!isDesktop) return;
    function onKey(event: KeyboardEvent) {
      if (event.key !== "[" || event.metaKey || event.ctrlKey || event.altKey || isTypingTarget(event.target)) return;
      event.preventDefault();
      togglePanel();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isDesktop, togglePanel]);

  useEffect(() => {
    function receive(event: Event) {
      const next = (event as CustomEvent<ScheduleDocument>).detail;
      if (next?.items) setSchedule(next);
    }
    window.addEventListener(SCHEDULE_REPLACE_EVENT, receive);
    return () => window.removeEventListener(SCHEDULE_REPLACE_EVENT, receive);
  }, []);

  useEffect(() => {
    if (focusedCourse && query.trim().toLocaleUpperCase("tr-TR") === focusedCourse.toLocaleUpperCase("tr-TR")) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      setSearching(true);
      setSearchError(false);
      void fetchScheduleSections(query, schedule.term || DEFAULT_SCHEDULE_TERM, 60)
        .then((response) => {
          if (cancelled) return;
          setResults(response.sections ?? []);
          setHasMore(Boolean(response.has_more));
          if (response.term_label && schedule.items.length === 0) {
            setSchedule((current) => ({ ...current, termLabel: response.term_label }));
          }
        })
        .catch(() => {
          if (!cancelled) {
            setResults([]);
            setSearchError(true);
          }
        })
        .finally(() => {
          if (!cancelled) setSearching(false);
        });
    }, 240);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [focusedCourse, query, schedule.items.length, schedule.term]);

  useEffect(() => {
    if (!focusedCourse) return;
    window.requestAnimationFrame(() => {
      courseRefs.current.get(focusedCourse)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
  }, [focusedCourse, groupedResults]);

  async function focusCourse(item: ScheduleItem) {
    const courseCode = item.courseCode;
    const requestId = focusRequest.current + 1;
    focusRequest.current = requestId;
    setFocusedCourse(courseCode);
    setExpandedCourse(courseCode);
    setQuery(courseCode);
    setSearching(true);
    setSearchError(false);
    try {
      const response = await fetchScheduleCourseSections(courseCode, schedule.term || DEFAULT_SCHEDULE_TERM);
      if (requestId !== focusRequest.current) return;
      setResults(response.sections ?? []);
      setHasMore(false);
    } catch {
      if (requestId !== focusRequest.current) return;
      setSearchError(true);
      toast.error(t("schedule.sectionLoadFailed", { course: courseCode }));
    } finally {
      if (requestId === focusRequest.current) setSearching(false);
    }
  }

  function addOrReplaceSection(section: ScheduleCatalogSection) {
    const item = scheduleItemFromCatalog(section);
    if (schedule.items.some((candidate) => candidate.crn && candidate.crn === item.crn)) {
      toast.info(t("schedule.alreadySelected"));
      return;
    }

    const bundleId = scheduleBundleId(item.courseCode);
    const otherCourses = schedule.items.filter((candidate) => candidate.bundleId !== bundleId);
    const currentBundle = schedule.items.filter((candidate) => candidate.bundleId === bundleId);

    if (item.componentKind === "primary") {
      const secondary = currentBundle.find((candidate) => candidate.componentKind === "secondary");
      const keepSecondary = secondary && groupsAreCompatible(item.section, secondary.section);
      replaceItems(
        [...otherCourses, item, ...(keepSecondary ? [secondary] : [])],
        keepSecondary
          ? t("schedule.primaryUpdated", { course: item.courseCode })
          : secondary
            ? t("schedule.incompatibleRemoved", { course: item.courseCode })
            : t("schedule.added", { course: item.courseCode }),
      );
      return;
    }

    const currentPrimary = currentBundle.find((candidate) => candidate.componentKind === "primary");
    const catalogPrimary = results
      .filter((candidate) => candidate.course_id === section.course_id)
      .find((candidate) => (
        scheduleComponentKind(candidate.component, candidate.component_code) === "primary"
        && groupsAreCompatible(candidate.section, section.section)
      ));
    const primary = currentPrimary && groupsAreCompatible(currentPrimary.section, item.section)
      ? currentPrimary
      : catalogPrimary
        ? scheduleItemFromCatalog(catalogPrimary)
        : currentPrimary;
    replaceItems(
      [...otherCourses, ...(primary ? [primary] : []), item],
      primary && !currentPrimary
        ? t("schedule.bundleAdded", { course: item.courseCode, component: item.component.toLocaleLowerCase(locale === "tr" ? "tr-TR" : "en-US") })
        : t("schedule.secondaryUpdated", { course: item.courseCode, component: item.component.toLocaleLowerCase(locale === "tr" ? "tr-TR" : "en-US") }),
    );
  }

  function removeBundle(item: ScheduleItem) {
    const bundle = schedule.items.filter((candidate) => candidate.bundleId === item.bundleId);
    replaceItems(
      schedule.items.filter((candidate) => candidate.bundleId !== item.bundleId),
      bundle.length > 1
        ? t("schedule.bundleRemoved", { course: item.courseCode })
        : t("schedule.removed", { course: item.courseCode }),
    );
  }

  async function copyCrns() {
    if (crns.length === 0) return;
    try {
      await navigator.clipboard.writeText(crns.join(" "));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error(t("schedule.copyFailed"));
    }
  }

  function clearSchedule() {
    setConfirmClear(true);
  }

  async function downloadLockScreenImage() {
    if (schedule.items.length === 0 || exporting) return;
    setExporting(true);
    try {
      await exportLockScreen(schedule, { theme: resolvedTheme, locale, tbaLabel: t("schedule.lockScreenTba") });
    } catch {
      toast.error(t("schedule.lockScreenFailed"));
    } finally {
      setExporting(false);
    }
  }

  function updateQuery(value: string) {
    focusRequest.current += 1;
    setFocusedCourse(null);
    setExpandedCourse(null);
    setQuery(value);
  }

  return (
    <AppShell
      title={t("schedule.title")}
      subtitle={schedule.termLabel}
      actions={
        <>
          <SyncIndicator state={syncState} />
          <div className="hidden items-center gap-1.5 lg:flex">
            <Button type="button" size="sm" variant="ghost" onClick={clearSchedule} disabled={schedule.items.length === 0}>
              <IconReset /> {t("common.clear")}
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => void downloadLockScreenImage()} disabled={schedule.items.length === 0 || exporting}>
              {exporting ? <IconSpinner className="animate-spin" /> : <IconDownload />} {t("schedule.lockScreen")}
            </Button>
            <Button type="button" size="sm" onClick={copyCrns} disabled={crns.length === 0}>
              {copied ? <IconCheck /> : <IconCopy />}
              {copied ? t("chat.copied") : t("chat.copyCrns")}
            </Button>
          </div>
        </>
      }
    >
      <div className="mx-auto h-full min-h-0 w-full max-w-[1920px] p-3 sm:p-4 lg:overflow-hidden lg:p-5">
        <div role="tablist" aria-label={t("schedule.title")} className="mb-3 grid grid-cols-2 gap-1 rounded-xl border border-border bg-card p-1 shadow-xs lg:hidden">
          {(["pick", "week"] as const).map((pane) => (
            <button
              key={pane}
              type="button"
              role="tab"
              aria-selected={mobilePane === pane}
              onClick={() => setMobilePane(pane)}
              className={`rounded-lg px-3 py-2 text-sm font-semibold transition-colors duration-base ${mobilePane === pane ? "bg-primary text-primary-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"}`}
            >
              {pane === "pick" ? t("schedule.tabPick") : t("schedule.tabWeek", { count: schedule.items.length })}
            </button>
          ))}
        </div>
        <div
          className={`grid h-[calc(100%-3.75rem)] min-h-0 gap-4 transition-[grid-template-columns] duration-moderate ease-standard lg:h-full ${
            panelCollapsed ? "lg:grid-cols-[4.25rem_minmax(0,1fr)]" : "lg:grid-cols-[clamp(300px,24vw,360px)_minmax(0,1fr)]"
          }`}
        >
          <aside
            id="schedule-course-panel"
            aria-label={t("schedule.pick")}
            className={`${mobilePane === "pick" ? "flex" : "hidden lg:flex"} min-h-0 flex-col overflow-hidden rounded-2xl border border-border bg-card text-card-foreground shadow-sm`}
          >
            {panelCollapsed ? (
              // Collapsed: the whole strip is the handle (a large target), with the chevron in
              // exactly the place the "collapse" chevron occupies when the panel is open.
              <button
                type="button"
                onClick={togglePanel}
                aria-expanded={false}
                aria-controls="schedule-course-panel"
                aria-keyshortcuts="["
                title={`${t("schedule.expandPanel")} · ${t("schedule.panelShortcut")}`}
                className="group flex h-full w-full flex-col items-center gap-4 p-4 text-left transition-colors duration-fast hover:bg-muted/60"
              >
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-border-strong bg-card text-foreground shadow-xs transition-colors duration-fast group-hover:border-primary/50 group-hover:text-primary-emphasis">
                  <IconChevronRight className="h-[18px] w-[18px]" />
                </span>
                <span className="sr-only">{t("schedule.expandPanel")}</span>
                <span aria-hidden="true" className="rotate-180 text-body-sm font-semibold text-foreground [writing-mode:vertical-rl]">
                  {t("schedule.tabPick")}
                </span>
                {uniqueCourseCount(schedule.items) > 0 && (
                  <span aria-hidden="true" className="grid h-6 min-w-[1.5rem] place-items-center rounded-full bg-primary-subtle px-1.5 text-caption font-semibold tabular text-primary-emphasis">
                    {uniqueCourseCount(schedule.items)}
                  </span>
                )}
              </button>
            ) : (
            <div className="flex min-h-0 flex-1 flex-col lg:min-w-[300px]">
            <div className="shrink-0 border-b border-border p-4">
              <div className="flex items-start gap-3">
                <button
                  type="button"
                  onClick={togglePanel}
                  aria-expanded={true}
                  aria-controls="schedule-course-panel"
                  aria-keyshortcuts="["
                  aria-label={t("schedule.collapsePanel")}
                  title={`${t("schedule.collapsePanel")} · ${t("schedule.panelShortcut")}`}
                  className="hidden h-9 w-9 shrink-0 place-items-center rounded-lg border border-border-strong bg-card text-muted-foreground shadow-xs transition-colors duration-fast hover:border-primary/50 hover:text-primary-emphasis lg:grid"
                >
                  <IconChevronLeft className="h-[18px] w-[18px]" />
                </button>
                <div className="min-w-0">
                  <h2 className="text-title text-foreground">{t("schedule.pick")}</h2>
                  <p className="mt-0.5 text-caption text-muted-foreground">{humanizeScheduleTerm(schedule.term, locale)}</p>
                </div>
              </div>
              <label className="relative mt-2.5 block">
                <IconSearch className="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-foreground" />
                <input
                  value={query}
                  onChange={(event) => updateQuery(event.target.value)}
                  placeholder={t("schedule.search")}
                  aria-label={t("schedule.search")}
                  className="h-11 w-full rounded-xl border border-border-strong bg-card pl-11 pr-10 text-sm text-foreground shadow-xs outline-none transition-[border-color,box-shadow] placeholder:text-muted-foreground hover:border-primary/40 focus:border-ring focus:ring-4 focus:ring-ring/20"
                />
                {query && (
                  <button type="button" onClick={() => updateQuery("")} aria-label={t("schedule.clearSearch")} className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted-foreground transition hover:bg-muted hover:text-foreground">
                    <IconClose className="h-4 w-4" />
                  </button>
                )}
              </label>
              <div className="mt-2.5 flex items-center gap-1" aria-label={t("schedule.filterDay")}>
                <span className="mr-auto text-caption font-medium text-muted-foreground">{t("schedule.byDay")}</span>
                {weekDays.map((day) => {
                  const active = dayFilters.includes(day.code);
                  return (
                    <button
                      key={day.code}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setDayFilters((current) => active ? current.filter((code) => code !== day.code) : [...current, day.code])}
                      className={`h-8 min-w-[2.5rem] rounded-lg px-2 text-caption font-semibold transition-colors duration-fast ${active ? "bg-primary text-primary-foreground shadow-sm" : "border border-border bg-card text-muted-foreground hover:border-primary/40 hover:text-foreground"}`}
                    >
                      {day.short}
                    </button>
                  );
                })}
              </div>
              <a
                  href="https://github.com/aburakayaz/suchedule"
                  target="_blank"
                  rel="noreferrer"
                  className="mt-3 inline-flex items-center gap-1 text-[0.7rem] font-medium text-muted-foreground underline-offset-2 transition hover:text-foreground hover:underline"
                >
                  <span>{t("schedule.reference")}</span> <IconExternal className="h-3 w-3 shrink-0" />
                </a>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto p-2 scrollbar-thin">
              {searching ? (
                <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
                  <IconSpinner className="h-4 w-4 animate-spin" /> {t("schedule.loading")}
                </div>
              ) : searchError ? (
                <div className="rounded-xl border border-dashed border-border bg-muted/30 p-5 text-center">
                  <p className="text-sm font-medium">{t("schedule.loadFailed")}</p>
                  <p className="mt-1 text-xs text-muted-foreground">{t("schedule.localSafe")}</p>
                </div>
              ) : groupedResults.length === 0 ? (
                <div className="rounded-xl border border-dashed border-border bg-muted/30 p-5 text-center text-sm text-muted-foreground">
                  {t("schedule.noResults")}
                </div>
              ) : (
                <ul className="space-y-1.5">
                  {groupedResults.map((group) => {
                    const open = expandedCourse === group.courseId;
                    const selectedCount = group.sections.filter((section) => schedule.items.some((item) => item.crn === String(section.crn))).length;
                    return (
                      <li
                        key={group.courseId}
                        ref={(node) => {
                          if (node) courseRefs.current.set(group.courseId, node);
                          else courseRefs.current.delete(group.courseId);
                        }}
                        className={`overflow-hidden rounded-xl border transition-[border-color,box-shadow] duration-base ${focusedCourse === group.courseId ? "border-primary/50 bg-primary-subtle/50 shadow-[0_0_0_3px_hsl(var(--primary)/0.10)]" : open ? "border-border-strong bg-card" : "border-transparent bg-card hover:border-border"}`}
                      >
                        <button type="button" aria-expanded={open} onClick={() => setExpandedCourse(open ? null : group.courseId)} className="flex w-full items-center gap-3 px-3 py-2.5 text-left transition-colors hover:bg-muted/60">
                          <span className="min-w-0 flex-1">
                            <span className="block font-ledger text-sm font-semibold text-foreground">{group.courseId}</span>
                            <span className="mt-0.5 block truncate text-xs text-muted-foreground">{group.title}</span>
                          </span>
                          {selectedCount > 0 && <span className="rounded-full bg-secondary-subtle px-2 py-0.5 text-[0.7rem] font-semibold text-secondary-emphasis">{t("schedule.selected", { count: selectedCount })}</span>}
                          {open ? <IconChevronDown className="h-4 w-4 text-muted-foreground" /> : <IconChevronRight className="h-4 w-4 text-muted-foreground" />}
                        </button>
                        {open && (
                          <div className="space-y-1.5 border-t border-border bg-muted/40 p-2">
                            {group.sections.map((section) => {
                              const selected = schedule.items.some((item) => item.crn === String(section.crn));
                              return (
                                <button
                                  key={`${section.course_id}-${section.crn}-${section.section}`}
                                  type="button"
                                  aria-pressed={selected}
                                  onClick={() => selected ? toast.info(t("schedule.alreadySelected")) : addOrReplaceSection(section)}
                                  className={`group w-full rounded-xl border p-2.5 text-left transition-[border-color,background-color,transform] duration-fast active:scale-[0.99] ${selected ? "border-primary/40 bg-primary-subtle text-foreground" : "border-border bg-card hover:border-primary/40"}`}
                                >
                                  <span className="flex items-start gap-2">
                                    <span className="min-w-0 flex-1">
                                      <span className="flex flex-wrap items-center gap-1 text-[11px]">
                                        <span className="rounded-md bg-muted px-1.5 py-0.5 font-ledger font-semibold">CRN {section.crn}</span>
                                        <span className="rounded-md bg-muted px-1.5 py-0.5 font-semibold">{t("common.section")} {section.section}</span>
                                        <span className="rounded-md bg-muted px-1.5 py-0.5 font-semibold">{section.component_label || section.component || t("schedule.defaultComponent")}</span>
                                      </span>
                                      <span className="mt-1.5 block text-xs font-semibold leading-relaxed text-foreground">{catalogSchedule(section, locale, t("schedule.noTime"))}</span>
                                      {section.instructors && <span className="mt-1 block truncate text-[11px] text-muted-foreground">{section.instructors}</span>}
                                    </span>
                                    {selected ? <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-primary text-primary-foreground"><IconCheck className="h-3.5 w-3.5" strokeWidth={2.5} /></span> : <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-primary-subtle text-primary-emphasis transition-colors group-hover:bg-primary group-hover:text-primary-foreground"><IconPlus className="h-3.5 w-3.5" strokeWidth={2.25} /></span>}
                                  </span>
                                </button>
                              );
                            })}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              {hasMore && !searching && <p className="px-2 py-3 text-center text-xs text-muted-foreground">{t("schedule.moreHint")}</p>}
            </div>
            </div>
            )}
          </aside>

          <section className={`${mobilePane === "week" ? "flex" : "hidden lg:flex"} min-h-0 min-w-0 flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-sm`}>
            <div className="flex shrink-0 flex-wrap items-center gap-x-6 gap-y-3 border-b border-border px-4 py-3 sm:px-5">
              <div className="mr-auto min-w-0">
                <h2 className="truncate text-title">{t("schedule.week")}</h2>
                <p className="truncate text-caption text-muted-foreground">{t("schedule.weekHint")}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <CreditChip total={creditSummary.total} unknown={creditsReady ? creditSummary.unknown : []} />
                <ConflictChip conflicts={conflicts} empty={schedule.items.length === 0} />
              </div>
              <div className="flex items-center gap-1.5 lg:hidden">
                <button type="button" onClick={copyCrns} disabled={crns.length === 0} aria-label={t("chat.copyCrns")} title={t("chat.copyCrns")} className="util-btn h-10 w-10 border border-border disabled:opacity-40">{copied ? <IconCheck className="h-[18px] w-[18px]" /> : <IconCopy className="h-[18px] w-[18px]" />}</button>
                <button type="button" onClick={() => void downloadLockScreenImage()} disabled={schedule.items.length === 0 || exporting} aria-label={t("schedule.lockScreen")} title={t("schedule.lockScreen")} className="util-btn h-10 w-10 border border-border disabled:opacity-40">{exporting ? <IconSpinner className="h-[18px] w-[18px] animate-spin" /> : <IconDownload className="h-[18px] w-[18px]" />}</button>
              </div>
            </div>

            {tbaItems.length > 0 && (
              <div className="flex shrink-0 items-center gap-2 border-b border-border bg-muted/40 px-4 py-2">
                <IconClock className="h-4 w-4 shrink-0 text-primary-emphasis" />
                <span className="shrink-0 text-caption font-semibold text-muted-foreground">{t("schedule.lockScreenTba")}</span>
                <div className="flex min-w-0 flex-1 gap-1.5 overflow-x-auto scrollbar-thin">
                  {tbaItems.map((item) => (
                    <span key={item.id} className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-border bg-card py-1 pl-2 pr-1 text-xs font-semibold">
                      <button type="button" onClick={() => void focusCourse(item)} className="hover:text-primary-emphasis">{item.courseCode} · {item.section || item.component}</button>
                      <button type="button" onClick={() => removeBundle(item)} aria-label={t("schedule.removeBundle", { course: item.courseCode })} className="grid h-6 w-6 place-items-center rounded-md text-muted-foreground hover:bg-destructive/10 hover:text-destructive-emphasis"><IconClose className="h-3.5 w-3.5" /></button>
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className={`relative min-h-0 flex-1 p-3 ${isPhone ? "overflow-y-auto" : "overflow-hidden"}`}>
              {isPhone ? (
                <DayList
                  items={schedule.items}
                  conflicts={conflicts}
                  onFocus={(item) => {
                    setMobilePane("pick");
                    void focusCourse(item);
                  }}
                  onRemove={removeBundle}
                />
              ) : (
                <WeekGrid items={schedule.items} conflicts={conflicts} onFocus={focusCourse} onRemove={removeBundle} />
              )}
              {schedule.items.length === 0 && (
                <div className="pointer-events-none absolute inset-0 grid place-items-center p-6">
                  <EmptyState
                    icon={IconCalendar}
                    title={t("schedule.emptyTitle")}
                    body={t("schedule.emptyBody")}
                    className="pointer-events-auto w-full max-w-sm border-solid bg-card/95 shadow-lg backdrop-blur"
                    compact
                  />
                </div>
              )}
            </div>
          </section>
        </div>
      </div>

      <ConfirmDialog
        open={confirmClear}
        title={t("schedule.clearConfirmTitle")}
        description={t("schedule.clearConfirm")}
        confirmLabel={t("common.clear")}
        destructive
        onConfirm={() => {
          replaceItems([], t("schedule.cleared"));
          setConfirmClear(false);
        }}
        onCancel={() => setConfirmClear(false)}
      />
    </AppShell>
  );
}

function SyncIndicator({ state }: { state: SyncState }) {
  const { t } = useLocale();
  if (state === "idle") return null;
  const label = state === "saving" ? t("schedule.saving") : state === "saved" ? t("common.saved") : t("schedule.offline");
  return (
    <span role="status" className="hidden items-center gap-1.5 text-caption text-muted-foreground sm:flex">
      {state === "saving" ? (
        <IconSpinner className="h-3.5 w-3.5 animate-spin" />
      ) : (
        <IconCheck className={`h-3.5 w-3.5 ${state === "saved" ? "text-secondary-emphasis" : ""}`} strokeWidth={2.25} />
      )}
      {label}
    </span>
  );
}

/** Quiet status chip: a small state dot and plain text on the card surface (no icon, no glow). */
function StatusChip({
  tone,
  title,
  label,
  children,
}: {
  tone: "ok" | "warning" | "danger" | "neutral";
  title?: string;
  label?: string;
  children: ReactNode;
}) {
  const dot = { ok: "bg-secondary", warning: "bg-warning", danger: "bg-destructive", neutral: "bg-border-strong" }[tone];
  const text = { ok: "text-foreground", warning: "text-warning", danger: "text-destructive-emphasis", neutral: "text-foreground" }[tone];
  return (
    <span
      role="status"
      title={title}
      aria-label={label}
      className={`inline-flex h-8 items-center gap-2 whitespace-nowrap rounded-full border border-border bg-card px-3 text-body-sm font-medium tabular ${text}`}
    >
      <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${dot}`} />
      {children}
    </span>
  );
}

/** "x/20 SU kredi": SU credits of the selected courses against the per-term maximum. */
function CreditChip({ total, unknown }: { total: number; unknown: string[] }) {
  const { t } = useLocale();
  const over = total > MAX_TERM_SU_CREDITS;
  const notes = [
    over ? t("schedule.creditsOver", { max: MAX_TERM_SU_CREDITS }) : t("schedule.creditsLabel", { count: total, max: MAX_TERM_SU_CREDITS }),
    unknown.length ? t("schedule.creditsUnknown", { courses: unknown.join(", ") }) : "",
  ].filter(Boolean);
  return (
    <StatusChip tone={over ? "warning" : "neutral"} title={notes.join(" ")} label={`${t("schedule.credits", { count: total, max: MAX_TERM_SU_CREDITS })}. ${notes.join(" ")}`}>
      {t("schedule.credits", { count: total, max: MAX_TERM_SU_CREDITS })}
      {unknown.length > 0 && <span aria-hidden="true" className="text-muted-foreground">+?</span>}
    </StatusChip>
  );
}

/** Conflicts stated plainly: "Çakışma yok" or "N çakışma" (first clash in the tooltip). */
function ConflictChip({ conflicts, empty }: { conflicts: ScheduleConflict[]; empty: boolean }) {
  const { locale, t } = useLocale();
  if (empty) return null;
  if (conflicts.length === 0) return <StatusChip tone="ok">{t("schedule.noConflicts")}</StatusChip>;
  const weekDays = localizedWeekDays(locale);
  const first = conflicts[0];
  const day = weekDays.find((candidate) => candidate.code === first.day)?.label ?? first.day;
  return (
    <StatusChip tone="danger" title={`${day} ${first.start}–${first.end}`}>
      {t("schedule.conflicts", { count: conflicts.length })}
    </StatusChip>
  );
}

function WeekGrid({
  items,
  conflicts,
  onFocus,
  onRemove,
}: {
  items: ScheduleItem[];
  conflicts: ScheduleConflict[];
  onFocus: (item: ScheduleItem) => void;
  onRemove: (item: ScheduleItem) => void;
}) {
  const { locale, t } = useLocale();
  const weekDays = localizedWeekDays(locale);
  const times = Array.from({ length: 12 }, (_, index) => GRID_START + index * 60);
  // The grid keeps a minimum height (about 70 px an hour) so a 50-minute class has room for its
  // code, time, section and room on separate lines; it scrolls rather than squeezing them.
  return (
    <div className="flex h-full min-h-0 flex-col overflow-auto rounded-xl border border-border bg-card scrollbar-thin">
      <div className="sticky top-0 z-30 grid h-11 w-full min-w-[680px] shrink-0 grid-cols-[64px_repeat(5,minmax(120px,1fr))] border-b border-border bg-muted">
        <div className="sticky left-0 z-20 grid place-items-center border-r border-border bg-muted text-caption font-semibold text-muted-foreground">{t("schedule.time")}</div>
        {weekDays.map((day) => <div key={day.code} className="grid place-items-center border-r border-border px-2 text-center font-display text-sm font-semibold text-foreground last:border-r-0">{day.label}</div>)}
      </div>
      <div className="grid min-h-[48rem] w-full min-w-[680px] flex-1 grid-cols-[64px_repeat(5,minmax(120px,1fr))]">
        <div className="sticky left-0 z-20 border-r border-border bg-card">
          {times.map((time, index) => {
            const top = ((time - GRID_START) / GRID_DURATION) * 100;
            const transform = index === 0 ? "translateY(6px)" : index === times.length - 1 ? "translateY(calc(-100% - 6px))" : "translateY(-50%)";
            return (
              <span key={time} className="absolute inset-x-0 z-10 px-2 text-right font-ledger text-[0.78rem] font-semibold tabular-nums text-foreground/75" style={{ top: `${top}%`, transform }}>
                {String(Math.floor(time / 60)).padStart(2, "0")}:{String(time % 60).padStart(2, "0")}
              </span>
            );
          })}
        </div>
        {weekDays.map((day) => {
          const dayEvents = layoutDay(items, day.code, conflicts);
          return (
            <div key={day.code} className="relative min-w-0 border-r border-border bg-card last:border-r-0">
              {times.map((time, index) => <span key={time} className={`pointer-events-none absolute inset-x-0 border-t ${index % 2 ? "border-dashed border-border/60" : "border-border"}`} style={{ top: `${((time - GRID_START) / GRID_DURATION) * 100}%` }} />)}
              {dayEvents.map((event) => {
                const top = ((event.start - GRID_START) / GRID_DURATION) * 100;
                const height = ((event.end - event.start) / GRID_DURATION) * 100;
                const left = (event.lane / event.laneCount) * 100;
                const width = 100 / event.laneCount;
                const section = event.item.section || event.item.component;
                return (
                  <div
                    key={event.key}
                    role="group"
                    aria-label={`${event.item.courseCode} ${section} ${event.meeting.start}-${event.meeting.end}${event.room ? ` ${event.room}` : ""}`}
                    title={`${event.item.courseCode} · ${event.item.title}\n${event.meeting.start}–${event.meeting.end} · ${section}${event.room ? ` · ${event.room}` : ""}`}
                    className={`group/event absolute z-10 overflow-hidden rounded-lg text-white shadow-sm transition-[box-shadow,transform] duration-base ease-standard animate-in fade-in zoom-in-95 hover:z-20 hover:-translate-y-px hover:shadow-lg motion-reduce:transform-none ${event.conflict ? "ring-2 ring-destructive/60 ring-offset-1 ring-offset-card" : ""}`}
                    style={{
                      backgroundColor: event.conflict ? "hsl(var(--cat-conflict))" : colourFor(event.item.courseCode),
                      boxShadow: event.conflict ? undefined : "inset 3px 0 0 rgba(255,255,255,0.35)",
                      top: `calc(${top}% + 2px)`,
                      height: `max(calc(${height}% - 4px), 52px)`,
                      left: `calc(${left}% + 3px)`,
                      width: `calc(${width}% - 6px)`,
                      backgroundImage: event.conflict ? "linear-gradient(135deg, rgba(255,255,255,.10) 25%, transparent 25%, transparent 50%, rgba(255,255,255,.10) 50%, rgba(255,255,255,.10) 75%, transparent 75%)" : undefined,
                      backgroundSize: event.conflict ? "12px 12px" : undefined,
                    }}
                  >
                    <button type="button" onClick={() => void onFocus(event.item)} className="h-full w-full min-w-0 px-2 py-1.5 pr-7 text-left leading-tight">
                      <span className="block truncate text-[0.875rem] font-bold">{event.item.courseCode}</span>
                      <span className="mt-0.5 block whitespace-nowrap font-ledger text-[0.75rem] font-semibold tabular-nums">
                        {event.meeting.start}–{event.meeting.end}
                      </span>
                      <span className="mt-0.5 block break-words text-[0.75rem] font-semibold">
                        {section}
                        {event.room && <span className="font-medium"> · {event.room}</span>}
                      </span>
                      {event.conflict && <span className="mt-1 inline-flex items-center gap-1 rounded bg-white/20 px-1.5 py-0.5 text-[10px] font-bold"><IconAlert className="h-3 w-3" /> {t("schedule.conflicting")}</span>}
                    </button>
                    <button
                      type="button"
                      onClick={(eventClick) => {
                        eventClick.stopPropagation();
                        onRemove(event.item);
                      }}
                      aria-label={t("schedule.removeBundle", { course: event.item.courseCode })}
                      className="absolute right-1 top-1 grid h-7 w-7 place-items-center rounded-md bg-black/15 text-white/90 transition hover:bg-white hover:text-night focus-visible:bg-white focus-visible:text-night md:opacity-0 md:group-hover/event:opacity-100 md:focus-visible:opacity-100"
                    >
                      <IconClose className="h-3.5 w-3.5" />
                    </button>
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** Phones: the week as a list, one day after another, each class on its own legible row. */
function DayList({
  items,
  conflicts,
  onFocus,
  onRemove,
}: {
  items: ScheduleItem[];
  conflicts: ScheduleConflict[];
  onFocus: (item: ScheduleItem) => void;
  onRemove: (item: ScheduleItem) => void;
}) {
  const { locale, t } = useLocale();
  const days = localizedWeekDays(locale)
    .map((day) => ({ day, events: layoutDay(items, day.code, conflicts) }))
    .filter(({ events }) => events.length > 0);
  if (days.length === 0) return null;
  return (
    <div className="space-y-5">
      {days.map(({ day, events }) => (
        <section key={day.code} aria-label={day.label}>
          <h3 className="px-1 text-body-sm font-semibold text-muted-foreground">{day.label}</h3>
          <ul className="mt-2 space-y-2">
            {events.map((event) => {
              const section = event.item.section || event.item.component;
              return (
                <li
                  key={event.key}
                  className={`flex items-stretch overflow-hidden rounded-xl border bg-card ${event.conflict ? "border-destructive/50" : "border-border"}`}
                >
                  <span
                    aria-hidden="true"
                    className="w-1.5 shrink-0"
                    style={{ backgroundColor: event.conflict ? "hsl(var(--cat-conflict))" : colourFor(event.item.courseCode) }}
                  />
                  <button type="button" onClick={() => onFocus(event.item)} className="flex min-w-0 flex-1 items-center gap-3 px-3 py-3 text-left">
                    <span className="w-[4.25rem] shrink-0 font-ledger text-sm font-semibold leading-tight tabular-nums text-foreground">
                      {event.meeting.start}
                      <span className="block text-caption font-medium text-muted-foreground">{event.meeting.end}</span>
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-baseline gap-x-2">
                        <span className="text-base font-bold text-foreground">{event.item.courseCode}</span>
                        <span className="text-sm font-semibold text-foreground">{section}</span>
                      </span>
                      {event.room && <span className="mt-0.5 block text-sm text-muted-foreground">{event.room}</span>}
                      {event.conflict && <span className="mt-0.5 block text-caption font-semibold text-destructive-emphasis">{t("schedule.conflicting")}</span>}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onRemove(event.item)}
                    aria-label={t("schedule.removeBundle", { course: event.item.courseCode })}
                    className="grid w-11 shrink-0 place-items-center text-muted-foreground transition-colors hover:bg-destructive/10 hover:text-destructive-emphasis"
                  >
                    <IconClose className="h-4 w-4" />
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}
