import type { ReactNode, SVGProps } from 'react'

/**
 * Единый набор line-иконок GEO (DESIGN.md §7): сетка 20×20, `stroke=currentColor`,
 * `fill: none`. Эмодзи как иконки запрещены — сюда добавляются новые по мере нужды.
 * Цвет наследуется от текста; размер — через `size`.
 */
const ICONS = {
  folder: <path d="M3 6a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />,
  users: (
    <>
      <circle cx="8" cy="8" r="3" />
      <path d="M2 18a6 6 0 0 1 12 0" />
      <path d="M15 6a3 3 0 0 1 0 6" />
      <path d="M14 18a6 6 0 0 1 4-5.7" />
    </>
  ),
  shield: (
    <>
      <path d="M10 2l6 3v5c0 4-2.7 6.7-6 8-3.3-1.3-6-4-6-8V5z" />
      <path d="M7.5 10l1.8 1.8L13 8" />
    </>
  ),
  list: (
    <>
      <path d="M7 5h11M7 10h11M7 15h11" />
      <circle cx="3.5" cy="5" r="1" />
      <circle cx="3.5" cy="10" r="1" />
      <circle cx="3.5" cy="15" r="1" />
    </>
  ),
  inbox: (
    <>
      <path d="M3 13l2.5-8h9L17 13" />
      <path d="M3 13v3a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-3" />
      <path d="M3 13h4l1.5 2h3L13 13h4" />
    </>
  ),
  upload: (
    <>
      <path d="M10 14V4" />
      <path d="M6 8l4-4 4 4" />
      <path d="M4 16h12" />
    </>
  ),
  clipboard: (
    <>
      <rect x="5" y="4" width="10" height="14" rx="2" />
      <path d="M8 4V3h4v1" />
      <path d="M8 9h4M8 12h4" />
    </>
  ),
  map: (
    <>
      <path d="M10 2a5 5 0 0 0-5 5c0 4 5 11 5 11s5-7 5-11a5 5 0 0 0-5-5z" />
      <circle cx="10" cy="7" r="1.8" />
    </>
  ),
  menu: <path d="M3 5.5h14M3 10h14M3 14.5h14" />,
  layers: <path d="m2 6 8-4 8 4-8 4zM2 10l8 4 8-4M2 14l8 4 8-4" />,
  fit: <path d="M3 7V3h4m6 0h4v4m0 6v4h-4M7 17H3v-4M8 8h4v4H8z" />,
  minus: <path d="M4 10h12" />,
  edit: <path d="m3 13 10-10a2.8 2.8 0 0 1 4 4L7 17l-5 1zM11 5l4 4" />,
  panel: <><rect x="2" y="3" width="16" height="14" rx="2" /><path d="M12 3v14" /></>,
  route: <><circle cx="5" cy="15" r="2" /><circle cx="15" cy="5" r="2" /><path d="M7 15h7a2.5 2.5 0 0 0 0-5H6a2.5 2.5 0 0 1 0-5h7" /></>,
  logout: <path d="M8 3H4a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h4m5-11 4 4-4 4m4-4H7" />,
  flask: <path d="M7 2.5h6M8 3v5l-4.5 7.5A1.4 1.4 0 0 0 4.7 18h10.6a1.4 1.4 0 0 0 1.2-2.5L12 8V3M6 12.5h8" />,
  mountain: <path d="m1.5 16 6-11 4 7 2.5-4 4.5 8zM5.5 9l2 1.5 2-1.5" />,
  more: (
    <>
      <circle cx="10" cy="4" r="1.4" fill="currentColor" stroke="none" />
      <circle cx="10" cy="10" r="1.4" fill="currentColor" stroke="none" />
      <circle cx="10" cy="16" r="1.4" fill="currentColor" stroke="none" />
    </>
  ),
  download: (
    <>
      <path d="M10 3v9" />
      <path d="M6 8l4 4 4-4" />
      <path d="M4 16h12" />
    </>
  ),
  check: <path d="M4 10.5l3.5 3.5L16 6" />,
  plus: <path d="M10 4v12M4 10h12" />,
  search: (
    <>
      <circle cx="9" cy="9" r="5" />
      <path d="M17 17l-3.6-3.6" />
    </>
  ),
  close: <path d="M5 5l10 10M15 5L5 15" />,
  chevronDown: <path d="M5 8l5 5 5-5" />,
  warning: (
    <>
      <path d="M10 3l8 14H2z" />
      <path d="M10 8v4M10 15h.01" />
    </>
  ),
  lock: (
    <>
      <rect x="4.5" y="9" width="11" height="8" rx="2" />
      <path d="M7 9V6.5a3 3 0 0 1 6 0V9" />
    </>
  ),
  grip: (
    <>
      <circle cx="7.5" cy="5" r="1.1" fill="currentColor" stroke="none" />
      <circle cx="7.5" cy="10" r="1.1" fill="currentColor" stroke="none" />
      <circle cx="7.5" cy="15" r="1.1" fill="currentColor" stroke="none" />
      <circle cx="12.5" cy="5" r="1.1" fill="currentColor" stroke="none" />
      <circle cx="12.5" cy="10" r="1.1" fill="currentColor" stroke="none" />
      <circle cx="12.5" cy="15" r="1.1" fill="currentColor" stroke="none" />
    </>
  ),
  star: <path d="M10 3l2.1 4.3 4.7.7-3.4 3.3.8 4.7L10 13.8 5.8 16l.8-4.7L3.2 8l4.7-.7z" />,
  trash: (
    <>
      <path d="M4 6h12" />
      <path d="M8 6V4h4v2" />
      <path d="M6 6l.8 10h6.4L14 6" />
      <path d="M9 9v5M11 9v5" />
    </>
  ),
} as const

export type IconName = keyof typeof ICONS

type IconProps = { name: IconName; size?: number } & Omit<
  SVGProps<SVGSVGElement>,
  'name'
>

export function Icon({ name, size = 20, ...props }: IconProps): ReactNode {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      {ICONS[name]}
    </svg>
  )
}
