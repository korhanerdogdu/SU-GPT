import type { ReactNode, SVGProps } from "react";
import { cn } from "@/lib/utils";

/**
 * adviSU icon set — drawn for this product, not taken from a stock library.
 *
 * Rules (docs/design_system.md § Icons, tokens.json `icon`):
 *   - 24-unit grid, 20-unit live area (2 units of padding on every side);
 *   - 1.75 stroke, round caps and joins, no fills except dots and the "auto" half-disc;
 *   - 2.5 corner radius on rectangles; curves echo the logo (the book's page arc, the bubble tail);
 *   - sizes 16 / 20 / 24 only; colour is always `currentColor`.
 */

export interface IconProps extends Omit<SVGProps<SVGSVGElement>, "children"> {
  /** Accessible name. Omit for decorative icons (the default), which are hidden from assistive tech. */
  title?: string;
  size?: number;
}

export type IconComponent = ((props: IconProps) => JSX.Element) & { iconName: string };

function make(name: string, body: ReactNode): IconComponent {
  const Icon = ({ title, size, className, strokeWidth, ...rest }: IconProps) => (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth ?? 1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      focusable="false"
      data-icon={name}
      className={cn("h-5 w-5 shrink-0", className)}
      {...rest}
    >
      {body}
    </svg>
  );
  Icon.displayName = `Icon${name}`;
  return Object.assign(Icon, { iconName: name });
}

const dot = (cx: number, cy: number, r = 1.15) => <circle cx={cx} cy={cy} r={r} fill="currentColor" stroke="none" />;

// ── Navigation
export const IconChat = make(
  "Chat",
  <>
    <path d="M5 20V7a2.5 2.5 0 0 1 2.5-2.5h10A2.5 2.5 0 0 1 20 7v6.5a2.5 2.5 0 0 1-2.5 2.5H9.2Z" />
    <path d="M9 9h7M9 12h4" />
  </>,
);
export const IconCalendar = make(
  "Calendar",
  <>
    <rect x="3.5" y="5" width="17" height="15" rx="2.5" />
    <path d="M3.5 9.5h17M8 3v3.5M16 3v3.5" />
    <path d="M7.5 13.25h2M11 13.25h2M14.5 13.25h2M7.5 16.5h2M11 16.5h2" />
  </>,
);
export const IconBook = make(
  "Book",
  <>
    <path d="M12 7C10 5.4 7 4.8 3.5 5.3v13c3.5-.5 6.5.1 8.5 1.7 2-1.6 5-2.2 8.5-1.7v-13C17 4.8 14 5.4 12 7Z" />
    <path d="M12 7v13" />
  </>,
);
export const IconCap = make(
  "Cap",
  <>
    <path d="M2.5 9.5 12 5.25l9.5 4.25L12 13.75Z" />
    <path d="M6.5 11.5v4.25c1.5 1.6 3.4 2.5 5.5 2.5s4-.9 5.5-2.5V11.5" />
    <path d="M21.5 9.5v4.75" />
  </>,
);
export const IconPipeline = make(
  "Pipeline",
  <>
    <circle cx="6" cy="6" r="2.5" />
    <circle cx="18" cy="12" r="2.5" />
    <circle cx="6" cy="18" r="2.5" />
    <path d="M8.5 6h2a3 3 0 0 1 3 3v3h2M8.5 18h2a3 3 0 0 0 3-3v-3" />
  </>,
);
export const IconSignOut = make(
  "SignOut",
  <>
    <path d="M13.5 4.5h3.5A2.5 2.5 0 0 1 19.5 7v10a2.5 2.5 0 0 1-2.5 2.5h-3.5" />
    <path d="M9 8 5 12l4 4M5 12h10" />
  </>,
);
export const IconMore = make("More", <>{dot(12, 5.5, 1.4)}{dot(12, 12, 1.4)}{dot(12, 18.5, 1.4)}</>);
export const IconHelp = make(
  "Help",
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M9.6 9.6a2.5 2.5 0 0 1 4.85.85c0 1.75-2.45 2.15-2.45 3.8" />
    {dot(12, 16.9)}
  </>,
);
export const IconGlobe = make(
  "Globe",
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M3.5 12h17M12 3.5c2.3 2.4 3.5 5.2 3.5 8.5s-1.2 6.1-3.5 8.5c-2.3-2.4-3.5-5.2-3.5-8.5s1.2-6.1 3.5-8.5Z" />
  </>,
);
export const IconSun = make(
  "Sun",
  <>
    <circle cx="12" cy="12" r="3.75" />
    <path d="M12 3v1.75M12 19.25V21M3 12h1.75M19.25 12H21M5.6 5.6l1.25 1.25M17.15 17.15l1.25 1.25M5.6 18.4l1.25-1.25M17.15 6.85l1.25-1.25" />
  </>,
);
export const IconMoon = make("Moon", <path d="M19.5 14.6A7.6 7.6 0 0 1 9.4 4.5a7.6 7.6 0 1 0 10.1 10.1Z" />);
export const IconAuto = make(
  "Auto",
  <>
    <circle cx="12" cy="12" r="8" />
    <path d="M12 4a8 8 0 0 1 0 16Z" fill="currentColor" stroke="none" />
  </>,
);

// ── Directions
export const IconArrowRight = make("ArrowRight", <path d="M5 12h14M13 6l6 6-6 6" />);
export const IconArrowLeft = make("ArrowLeft", <path d="M19 12H5M11 6l-6 6 6 6" />);
export const IconArrowUp = make("ArrowUp", <path d="M12 19V5M6 11l6-6 6 6" />);
export const IconArrowDown = make("ArrowDown", <path d="M12 5v14M6 13l6 6 6-6" />);
export const IconArrowUpRight = make("ArrowUpRight", <path d="M7 17 17 7M8.5 7H17v8.5" />);
export const IconChevronDown = make("ChevronDown", <path d="m6.5 9.5 5.5 5.5 5.5-5.5" />);
export const IconChevronRight = make("ChevronRight", <path d="m9.5 6.5 5.5 5.5-5.5 5.5" />);
export const IconChevronLeft = make("ChevronLeft", <path d="m14.5 6.5-5.5 5.5 5.5 5.5" />);
export const IconCornerDownRight = make("CornerDownRight", <path d="M5 4.5v6a3 3 0 0 0 3 3h11M15 9.5l4 4-4 4" />);

// ── Actions
export const IconPlus = make("Plus", <path d="M12 5v14M5 12h14" />);
export const IconMinus = make("Minus", <path d="M6 12h12" />);
export const IconStop = make("Stop", <rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" />);
export const IconClose = make("Close", <path d="M6.5 6.5l11 11M17.5 6.5l-11 11" />);
export const IconCheck = make("Check", <path d="m5 12.5 4.5 4.5L19 7.5" />);
export const IconNewChat = make(
  "NewChat",
  <>
    <path d="M5 20V7a2.5 2.5 0 0 1 2.5-2.5h10A2.5 2.5 0 0 1 20 7v6.5a2.5 2.5 0 0 1-2.5 2.5H9.2Z" />
    <path d="M12.5 7.5v5M10 10h5" />
  </>,
);
export const IconPaperclip = make(
  "Paperclip",
  <path d="m19.5 11.5-7.4 7.4a4.75 4.75 0 0 1-6.7-6.7l7.6-7.6a3.15 3.15 0 0 1 4.45 4.45l-7.6 7.6a1.6 1.6 0 0 1-2.25-2.25l7-7" />,
);
export const IconPanel = make(
  "Panel",
  <>
    <rect x="3.5" y="4.5" width="17" height="15" rx="2.5" />
    <path d="M9.5 4.5v15M6 8.5h1M6 11h1" />
  </>,
);
export const IconCopy = make(
  "Copy",
  <>
    <rect x="8.5" y="8.5" width="11" height="11" rx="2.5" />
    <path d="M15.5 8.5V7a2.5 2.5 0 0 0-2.5-2.5H7A2.5 2.5 0 0 0 4.5 7v6A2.5 2.5 0 0 0 7 15.5h1.5" />
  </>,
);
export const IconDownload = make("Download", <path d="M12 4v11M7 10.5l5 5 5-5M5 19.5h14" />);
export const IconUpload = make("Upload", <path d="M12 15.5V4.5M7 9l5-5 5 5M5 19.5h14" />);
export const IconSheet = make(
  "Sheet",
  <>
    <rect x="4" y="3.5" width="16" height="17" rx="2.5" />
    <path d="M4 9h16M4 14.5h16M10 9v11.5" />
  </>,
);
export const IconTrash = make(
  "Trash",
  <>
    <path d="M4.5 7h15M9.5 7V5.25c0-.7.55-1.25 1.25-1.25h2.5c.7 0 1.25.55 1.25 1.25V7" />
    <path d="m6.5 7 .8 11.2A2.5 2.5 0 0 0 9.8 20.5h4.4a2.5 2.5 0 0 0 2.5-2.3L17.5 7M10.5 11v5.5M13.5 11v5.5" />
  </>,
);
export const IconPin = make("Pin", <path d="M9 3.5h6M10 3.5v5L7 12.5h10l-3-4v-5M12 12.5v8" />);
export const IconPinOff = make("PinOff", <path d="M9 3.5h6M14 3.5v5l3 4H12M10 6v2.5L7 12.5h5M12 12.5v8M4 4l16 16" />);
export const IconPencil = make(
  "Pencil",
  <path d="M4.5 19.5 5.6 15 15.4 5.2a2 2 0 0 1 2.8 0l.6.6a2 2 0 0 1 0 2.8L9 18.4ZM13.5 7.1l3.4 3.4" />,
);
export const IconSearch = make(
  "Search",
  <>
    <circle cx="10.75" cy="10.75" r="6.25" />
    <path d="m15.5 15.5 4.5 4.5" />
  </>,
);
export const IconReset = make("Reset", <path d="M4.75 12a7.25 7.25 0 1 0 2.4-5.4M4.75 4.5v4h4" />);
export const IconSave = make(
  "Save",
  <>
    <path d="M5 6.5A2 2 0 0 1 7 4.5h9l3 3V17.5a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2Z" />
    <path d="M8.5 4.5v4h6v-4M8.5 19.5v-5h7v5" />
  </>,
);
export const IconExternal = make(
  "External",
  <path d="M14 4.5h5.5V10M19.5 4.5 11 13M17.5 14v3.5a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2H10" />,
);
export const IconEye = make(
  "Eye",
  <>
    <path d="M2.75 12C4.6 8 8 5.75 12 5.75S19.4 8 21.25 12C19.4 16 16 18.25 12 18.25S4.6 16 2.75 12Z" />
    <circle cx="12" cy="12" r="2.75" />
  </>,
);
export const IconEyeOff = make(
  "EyeOff",
  <path d="M9.9 6A9.6 9.6 0 0 1 12 5.75c4 0 7.4 2.25 9.25 6.25a11.4 11.4 0 0 1-2.4 3.4M6.4 7.6A11.3 11.3 0 0 0 2.75 12C4.6 16 8 18.25 12 18.25c1.8 0 3.4-.45 4.8-1.25M10.1 10.1a2.75 2.75 0 0 0 3.8 3.8M4 4l16 16" />,
);

// ── Objects and status
export const IconUser = make(
  "User",
  <>
    <circle cx="12" cy="8.5" r="3.75" />
    <path d="M5 19.5c1.3-3 3.9-4.5 7-4.5s5.7 1.5 7 4.5" />
  </>,
);
export const IconKey = make(
  "Key",
  <>
    <circle cx="8" cy="15" r="3.75" />
    <path d="M10.7 12.3 19 4M15.5 7.5l2.5 2.5M13.5 9.5l2 2" />
  </>,
);
export const IconMail = make(
  "Mail",
  <>
    <rect x="3.5" y="5.5" width="17" height="13" rx="2.5" />
    <path d="m4.5 7.5 7.5 5.5 7.5-5.5" />
  </>,
);
export const IconLock = make(
  "Lock",
  <>
    <rect x="5" y="10.5" width="14" height="10" rx="2.5" />
    <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
    {dot(12, 15.5)}
  </>,
);
export const IconCalculator = make(
  "Calculator",
  <>
    <rect x="5" y="3.5" width="14" height="17" rx="2.5" />
    <path d="M8.5 7.5h7" />
    {dot(9, 12)}
    {dot(12, 12)}
    {dot(15, 12)}
    {dot(9, 15.75)}
    {dot(12, 15.75)}
    {dot(15, 15.75)}
  </>,
);
export const IconAbstain = make(
  "Abstain",
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M6 18 18 6" />
  </>,
);
export const IconShieldCheck = make(
  "ShieldCheck",
  <>
    <path d="M12 3.5 19 6v5.5c0 4.4-2.9 7.8-7 9-4.1-1.2-7-4.6-7-9V6Z" />
    <path d="m9 12 2.2 2.2L15.2 10" />
  </>,
);
export const IconShieldX = make(
  "ShieldX",
  <>
    <path d="M12 3.5 19 6v5.5c0 4.4-2.9 7.8-7 9-4.1-1.2-7-4.6-7-9V6Z" />
    <path d="m9.75 9.75 4.5 4.5M14.25 9.75l-4.5 4.5" />
  </>,
);
export const IconListCheck = make("ListCheck", <path d="m4 7 1.75 1.75L9 5.5M4 15l1.75 1.75L9 13.5M12.5 7.5H20M12.5 15.5H20" />);
export const IconTrend = make("Trend", <path d="m3.5 17 6-6 3.5 3.5 7.5-7.5M15 7h5.5v5.5" />);
export const IconLayers = make("Layers", <path d="M12 4 3.5 8.25 12 12.5l8.5-4.25ZM3.5 12.25 12 16.5l8.5-4.25M3.5 16.25 12 20.5l8.5-4.25" />);
export const IconAudit = make(
  "Audit",
  <>
    <rect x="5" y="4.5" width="14" height="16" rx="2.5" />
    <path d="M9 3.5h6v2.75H9ZM9 13l2 2 4-4" />
  </>,
);
export const IconInbox = make(
  "Inbox",
  <>
    <path d="M4 13.5 6.3 6a2 2 0 0 1 1.9-1.5h7.6a2 2 0 0 1 1.9 1.5l2.3 7.5V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z" />
    <path d="M4 13.5h4.5l1 2h5l1-2H20" />
  </>,
);
export const IconFileCode = make(
  "FileCode",
  <>
    <path d="M14 3.5H7.5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V8Z" />
    <path d="M14 3.5V8h4.5M10.5 12.5l-2 2 2 2M13.5 12.5l2 2-2 2" />
  </>,
);
export const IconFile = make(
  "File",
  <>
    <path d="M14 3.5H7.5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V8Z" />
    <path d="M14 3.5V8h4.5M9 13h6M9 16.5h4" />
  </>,
);
export const IconAlert = make(
  "Alert",
  <>
    <path d="M10.3 4.75a2 2 0 0 1 3.4 0l7 12a2 2 0 0 1-1.7 3H5a2 2 0 0 1-1.7-3Z" />
    <path d="M12 9.5v4" />
    {dot(12, 16.75)}
  </>,
);
export const IconInfo = make(
  "Info",
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 11v5" />
    {dot(12, 7.9)}
  </>,
);
export const IconCircleCheck = make(
  "CircleCheck",
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="m8.5 12.25 2.4 2.4 4.6-4.9" />
  </>,
);
export const IconCircleX = make(
  "CircleX",
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="m9.25 9.25 5.5 5.5M14.75 9.25l-5.5 5.5" />
  </>,
);
export const IconClock = make(
  "Clock",
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.5V12l3 2" />
  </>,
);
export const IconSpark = make(
  "Spark",
  <path d="M12 3.5c.6 4.3 2.2 6.1 6.5 6.75-4.3.65-5.9 2.45-6.5 6.75-.6-4.3-2.2-6.1-6.5-6.75 4.3-.65 5.9-2.45 6.5-6.75ZM18.5 15.5c.25 1.6.9 2.25 2.5 2.5-1.6.25-2.25.9-2.5 2.5-.25-1.6-.9-2.25-2.5-2.5 1.6-.25 2.25-.9 2.5-2.5Z" />,
);
export const IconSpinner = make(
  "Spinner",
  <>
    <circle cx="12" cy="12" r="8.5" opacity="0.2" />
    <path d="M12 3.5a8.5 8.5 0 0 1 8.5 8.5" />
  </>,
);

/** Every icon, for the gallery test and the design-system page. */
export const ICONS: IconComponent[] = [
  IconChat, IconCalendar, IconBook, IconCap, IconPipeline, IconSignOut, IconMore, IconHelp, IconGlobe, IconSun,
  IconMoon, IconAuto, IconArrowRight, IconArrowLeft, IconArrowUp, IconArrowDown, IconArrowUpRight, IconChevronDown,
  IconChevronRight, IconChevronLeft, IconCornerDownRight, IconPlus, IconClose, IconCheck, IconNewChat, IconPaperclip,
  IconPanel, IconCopy, IconDownload, IconUpload, IconSheet, IconTrash, IconPin, IconPinOff, IconPencil, IconSearch,
  IconReset, IconSave, IconExternal, IconEye, IconEyeOff, IconUser, IconKey, IconMail, IconLock, IconCalculator, IconAbstain,
  IconShieldCheck, IconShieldX, IconListCheck, IconTrend, IconLayers, IconAudit, IconInbox, IconFileCode, IconFile,
  IconAlert, IconInfo, IconCircleCheck, IconCircleX, IconClock, IconSpark, IconSpinner,
];
