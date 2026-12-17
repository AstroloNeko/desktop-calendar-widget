/* Crisp 1.5px geometric linear SVG icons for Windows desktop UI */
import type {SVGProps} from 'react'

type IconProps = SVGProps<SVGSVGElement> & {size?: number}

function Svg({size = 14, children, ...rest}: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...rest}
    >
      {children}
    </svg>
  )
}

export const ChevronLeftIcon = (p: IconProps) => (
  <Svg {...p}><path d="M10 3.5L5.5 8l4.5 4.5" /></Svg>
)

export const ChevronRightIcon = (p: IconProps) => (
  <Svg {...p}><path d="M6 3.5L10.5 8 6 12.5" /></Svg>
)

export const ArrowUpIcon = (p: IconProps) => (
  <Svg {...p}><path d="M8 13.5V2.5M3 7.5l5-5 5 5" /></Svg>
)

export const ChevronDownIcon = (p: IconProps) => (
  <Svg {...p}><path d="M3.5 6L8 10.5 12.5 6" /></Svg>
)

export const MoreHorizontalIcon = (p: IconProps) => (
  <Svg {...p} fill="currentColor" stroke="none">
    <circle cx="3.2" cy="8" r="1.25" />
    <circle cx="8" cy="8" r="1.25" />
    <circle cx="12.8" cy="8" r="1.25" />
  </Svg>
)

export const WorkbenchIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2" y="3" width="12" height="10" rx="1.6" />
    <path d="M2 6.5h12" />
    <path d="M10 6.5V13" />
  </Svg>
)

export const MinimizeIcon = (p: IconProps) => (
  <Svg {...p}><path d="M3.5 8h9" /></Svg>
)

export const PlusIcon = (p: IconProps) => (
  <Svg {...p}><path d="M8 3.2v9.6M3.2 8h9.6" /></Svg>
)

export const CheckIcon = (p: IconProps) => (
  <Svg {...p} strokeWidth={2}><path d="M3.5 8.4L6.6 11.4 12.5 4.8" /></Svg>
)

export const SearchIcon = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="7.2" cy="7.2" r="4.5" />
    <path d="M10.6 10.6L13.6 13.6" />
  </Svg>
)

export const SettingsIcon = (p: IconProps) => (
  <Svg {...p} strokeWidth={1.4}>
    <circle cx="8" cy="8" r="2.1" />
    <path d="M6.8 2.2h2.4l.4 1.5c.4.1.8.3 1.2.6l1.4-.5 1.2 2.1-1.1 1c.1.4.1.8 0 1.2l1.1 1-1.2 2.1-1.4-.5c-.4.3-.8.5-1.2.6l-.4 1.5H6.8l-.4-1.5c-.4-.1-.8-.3-1.2-.6l-1.4.5-1.2-2.1 1.1-1c-.1-.4-.1-.8 0-1.2l-1.1-1 1.2-2.1 1.4.5c.4-.3.8-.5 1.2-.6l.4-1.5z" />
  </Svg>
)

export const EditIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M11.2 2.7l2.1 2.1-7.4 7.4-2.6.5.5-2.6 7.4-7.4z" />
  </Svg>
)

export const TrashIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M3.2 4.5h9.6M6.2 4.5V3.1a.9.9 0 0 1 .9-.9h1.8a.9.9 0 0 1 .9.9v1.4M4.8 4.5l.6 8.3a1 1 0 0 0 1 .9h3.2a1 1 0 0 0 1-.9l.6-8.3" />
  </Svg>
)

export const HabitIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M12.6 5.4A5.2 5.2 0 1 0 13 9.2" />
    <path d="M12.8 2.8v2.8h-2.8" />
    <path d="M6.2 8.2l1.4 1.4 2.6-2.8" />
  </Svg>
)

export const PinIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M5.5 3h5l-.8 3.6 1.8 1.9v1H4.5v-1l1.8-1.9L5.5 3zM8 9.5V13.5" />
  </Svg>
)

export const CalendarGridIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.2" y="3.2" width="11.6" height="10.4" rx="1.6" />
    <path d="M2.2 6.8h11.6M5.5 2v2.4M10.5 2v2.4" />
  </Svg>
)

export const FlowLayoutIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.2" y="2.8" width="11.6" height="10.4" rx="1.5" />
    <path d="M2.2 6.2h11.6M2.2 9.7h11.6M6.2 6.2v7M10.2 6.2v7" />
  </Svg>
)

export const TimelineBarsIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.5 4.2h6.5M5 8h8.5M3.5 11.8h7" strokeWidth={1.7} />
  </Svg>
)

export const SidebarLeftIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.2" y="2.8" width="11.6" height="10.4" rx="1.6" />
    <path d="M6.2 2.8v10.4" />
  </Svg>
)

export const SidebarRightIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.2" y="2.8" width="11.6" height="10.4" rx="1.6" />
    <path d="M9.8 2.8v10.4" />
  </Svg>
)

export const CompactWindowIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.2" y="2.8" width="11.6" height="10.4" rx="1.6" />
    <rect x="8.2" y="6.8" width="3.8" height="4.4" rx=".8" />
  </Svg>
)

export const UndoIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M5.2 4.2L2.5 6.8l2.7 2.6" />
    <path d="M2.8 6.8h6.4a3.3 3.3 0 0 1 0 6.6H7.2" />
  </Svg>
)

export const RedoIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M10.8 4.2l2.7 2.6-2.7 2.6" />
    <path d="M13.2 6.8H6.8a3.3 3.3 0 0 0 0 6.6h2" />
  </Svg>
)

export const CloseIcon = (p: IconProps) => (
  <Svg {...p}><path d="M4 4l8 8M12 4l-8 8" /></Svg>
)

export const SendIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M13.5 2.5L7.4 8.6" />
    <path d="M13.5 2.5L9.5 13.5l-2.1-4.9-4.9-2.1 11-4z" />
  </Svg>
)

export const SparklesIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 2.2l1.2 3.4 3.4 1.2-3.4 1.2L8 11.4 6.8 8 3.4 6.8l3.4-1.2L8 2.2z" />
    <path d="M12.4 10.6l.5 1.3 1.3.5-1.3.5-.5 1.3-.5-1.3-1.3-.5 1.3-.5.5-1.3z" />
  </Svg>
)

export const ExternalWindowIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M9.5 2.5h4v4M13.5 2.5L7.8 8.2" />
    <path d="M12 8.8v3.1a1.4 1.4 0 0 1-1.4 1.4H4.1a1.4 1.4 0 0 1-1.4-1.4V5.4A1.4 1.4 0 0 1 4.1 4h3.1" />
  </Svg>
)

export const FilterIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.5 3.5h11l-4.2 5v4l-2.6 1.2V8.5l-4.2-5z" />
  </Svg>
)

export const TagIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.6 8.3V3.4a.8.8 0 0 1 .8-.8h4.9l5.1 5.1a1.1 1.1 0 0 1 0 1.6l-4.1 4.1a1.1 1.1 0 0 1-1.6 0L2.6 8.3z" />
    <circle cx="5.8" cy="5.8" r="0.9" fill="currentColor" stroke="none" />
  </Svg>
)

export const AlertTriangleIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 2.4L14 13H2L8 2.4z" />
    <path d="M8 6.4v3.1M8 11.4h.01" />
  </Svg>
)

export const RefreshIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M13.2 8a5.2 5.2 0 1 1-1.3-3.4" />
    <path d="M13.2 2.8v2.6h-2.6" />
  </Svg>
)

export const ReturnKeyIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M12.5 4.2v3.6a1.5 1.5 0 0 1-1.5 1.5H3.8" />
    <path d="M6.2 6.8L3.5 9.3l2.7 2.5" />
  </Svg>
)

export const PaletteIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 2.2a5.8 5.8 0 1 0 0 11.6h1a1.5 1.5 0 0 0 1.4-2.1 1.4 1.4 0 0 1 1.3-2h.8a1.5 1.5 0 0 0 1.5-1.5A5.8 5.8 0 0 0 8 2.2z" />
    <circle cx="5.4" cy="7.2" r=".7" fill="currentColor" stroke="none" />
    <circle cx="7.4" cy="5.1" r=".7" fill="currentColor" stroke="none" />
    <circle cx="10.4" cy="5.7" r=".7" fill="currentColor" stroke="none" />
  </Svg>
)

export const BellIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4.2 10.6h7.6l-.9-1.4V6.8a2.9 2.9 0 0 0-5.8 0v2.4l-.9 1.4z" />
    <path d="M6.6 12.4a1.5 1.5 0 0 0 2.8 0" />
  </Svg>
)

export const SmartphoneIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="4.5" y="2.2" width="7" height="11.6" rx="1.4" />
    <path d="M7.3 11.4h1.4" />
  </Svg>
)

export const DatabaseIcon = (p: IconProps) => (
  <Svg {...p}>
    <ellipse cx="8" cy="4.2" rx="4.8" ry="1.8" />
    <path d="M3.2 4.2v7.6c0 1 2.15 1.8 4.8 1.8s4.8-.8 4.8-1.8V4.2" />
    <path d="M3.2 8c0 1 2.15 1.8 4.8 1.8s4.8-.8 4.8-1.8" />
  </Svg>
)

export const InfoIcon = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="8" cy="8" r="5.6" />
    <path d="M8 7.4v3.4M8 5.2h.01" />
  </Svg>
)

export const KeyboardIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2" y="4" width="12" height="8" rx="1.5" />
    <path d="M4.5 6.8h.5M7 6.8h.5M9.5 6.8h.5M11.5 6.8h.5M5.2 9.4h5.6" />
  </Svg>
)

export const MaximizeIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="3" y="3" width="10" height="10" rx="1.4" />
  </Svg>
)

export const RestoreIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="3" y="5" width="8" height="8" rx="1.2" />
    <path d="M5.2 5V3.9a.9.9 0 0 1 .9-.9h6a.9.9 0 0 1 .9.9v6a.9.9 0 0 1-.9.9H11" />
  </Svg>
)

export const LayersIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 2.6L13.5 5.6 8 8.6 2.5 5.6 8 2.6z" />
    <path d="M3 8.4L8 11.1 13 8.4M3 10.9L8 13.6 13 10.9" />
  </Svg>
)

export const ClockIcon = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="8" cy="8" r="5.5" />
    <path d="M8 4.8v3.4l2.3 1.4" />
  </Svg>
)

export const BoltIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8.8 2.2L4.2 8.8h3.6L7.2 13.8l4.6-6.6H8.2l.6-5z" />
  </Svg>
)

export const ListChecksIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.8 4.8l1.2 1.2 2-2.2M8 4.8h5.2M2.8 8.6l1.2 1.2 2-2.2M8 8.6h5.2M8 12.2h5.2" />
  </Svg>
)

export const CopyIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="5.5" y="5.5" width="7.8" height="7.8" rx="1.4" />
    <path d="M10.5 5.5V4.1a1.4 1.4 0 0 0-1.4-1.4H4.1a1.4 1.4 0 0 0-1.4 1.4v5a1.4 1.4 0 0 0 1.4 1.4h1.4" />
  </Svg>
)

export const DownloadIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 2.6v7.6M5 7.4L8 10.4l3-3M3 13.2h10" />
  </Svg>
)

export const UploadIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 10.4V2.8M5 5.6L8 2.6l3 3M3 13.2h10" />
  </Svg>
)

export const ShieldCheckIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 2.2l4.8 1.8v3.7c0 3-2 5.2-4.8 6.1-2.8-.9-4.8-3.1-4.8-6.1V4L8 2.2z" />
    <path d="M5.7 8.1l1.5 1.5 3.1-3.2" />
  </Svg>
)

export const MemoNoteIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="3" y="2.4" width="10" height="11.2" rx="1.6" />
    <path d="M5.4 6h5.2M5.4 8.6h5.2M5.4 11.2h3.2" />
  </Svg>
)

export const ExpandDiagonalIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M9.5 2.5h4v4M13.5 2.5L9.2 6.8" />
    <path d="M6.5 13.5h-4v-4M2.5 13.5l4.3-4.3" />
  </Svg>
)

export const CheckCircleIcon = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="8" cy="8" r="5.6" />
    <path d="M5.6 8.1l1.7 1.7 3.2-3.4" />
  </Svg>
)

export const CircleIcon = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="8" cy="8" r="5.6" />
  </Svg>
)

export const SunIcon = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="8" cy="8" r="3" />
    <path d="M8 1.9v1.5M8 12.6v1.5M1.9 8h1.5M12.6 8h1.5M3.7 3.7l1.1 1.1M11.2 11.2l1.1 1.1M12.3 3.7l-1.1 1.1M4.8 11.2l-1.1 1.1" />
  </Svg>
)

export const PlugIcon = (p: IconProps) => (
  <Svg {...p}>
    <path d="M6 2.5v3M10 2.5v3" />
    <path d="M4.2 5.5h7.6v2.2a3.8 3.8 0 0 1-7.6 0V5.5z" />
    <path d="M8 11.5V14" />
  </Svg>
)

export const TerminalIcon = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2" y="3" width="12" height="10" rx="1.6" />
    <path d="M4.8 6.2L6.8 8l-2 1.8M8.2 10.2h3" />
  </Svg>
)
