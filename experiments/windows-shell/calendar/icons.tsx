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
