/** Small stroke icons (24×24, currentColor), so the app does not depend on emoji rendering. */
type Props = { className?: string }

function Svg({ className = 'h-5 w-5', children }: Props & { children: React.ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      {children}
    </svg>
  )
}

export const ChatIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M20 12a8 8 0 0 1-11.6 7.1L4 20l1-4A8 8 0 1 1 20 12Z" />
  </Svg>
)
export const TodayIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M12 4a8 8 0 1 0 8 8" />
    <path d="M12 4a8 8 0 0 1 8 8" strokeDasharray="2 3" />
    <path d="M12 8v4l2.5 2" />
  </Svg>
)
export const ListIcon = (p: Props) => (
  <Svg {...p}>
    <path d="m4 7 1.5 1.5L8 6M4 14l1.5 1.5L8 13" />
    <path d="M11 7.5h9M11 14.5h9M11 20h6" />
  </Svg>
)
export const HomeIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M4 11 12 4l8 7" />
    <path d="M6 9.5V20h12V9.5" />
    <path d="M10 20v-5h4v5" />
  </Svg>
)
export const CameraIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M4 8.5A1.5 1.5 0 0 1 5.5 7H8l1.5-2h5L16 7h2.5A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5Z" />
    <circle cx="12" cy="12.5" r="3.5" />
  </Svg>
)
export const SendIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M12 19V5M6 11l6-6 6 6" />
  </Svg>
)
export const CloseIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M6 6l12 12M18 6 6 18" />
  </Svg>
)
export const ChevronIcon = (p: Props) => (
  <Svg {...p}>
    <path d="m9 6 6 6-6 6" />
  </Svg>
)
export const CheckIcon = (p: Props) => (
  <Svg {...p}>
    <path d="m5 12.5 4.5 4.5L19 7.5" />
  </Svg>
)
export const MealIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M4 13h16a8 8 0 0 1-16 0Z" />
    <path d="M9 9c0-1.5 1-2 1-3.5M13 9c0-1.5 1-2 1-3.5" />
  </Svg>
)
export const RunIcon = (p: Props) => (
  <Svg {...p}>
    <circle cx="14.5" cy="4.5" r="1.8" />
    <path d="m7 21 3.5-5.5 3 2.5V21M9.5 12.5l2-4.5 3.5 2.5 3 1M11.5 8 8 9.5 6.5 12.5" />
  </Svg>
)
export const GoogleIcon = ({ className = 'h-5 w-5' }: Props) => (
  <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
    <path
      fill="#4285F4"
      d="M21.6 12.2c0-.7-.1-1.4-.2-2H12v3.8h5.4a4.6 4.6 0 0 1-2 3v2.5h3.2c1.9-1.7 3-4.3 3-7.3Z"
    />
    <path
      fill="#34A853"
      d="M12 22c2.7 0 5-.9 6.6-2.4l-3.2-2.5c-.9.6-2 1-3.4 1a6 6 0 0 1-5.6-4.1H3.1v2.6A10 10 0 0 0 12 22Z"
    />
    <path fill="#FBBC05" d="M6.4 14a6 6 0 0 1 0-3.9V7.5H3.1a10 10 0 0 0 0 9.1L6.4 14Z" />
    <path fill="#EA4335" d="M12 6c1.5 0 2.8.5 3.9 1.5l2.8-2.8A10 10 0 0 0 3.1 7.5L6.4 10A6 6 0 0 1 12 6Z" />
  </svg>
)
export const BookIcon = (p: Props) => (
  <Svg {...p}>
    <path d="M5 4.5h9.5A2.5 2.5 0 0 1 17 7v12.5H7.5A2.5 2.5 0 0 1 5 17Z" />
    <path d="M5 17a2.5 2.5 0 0 1 2.5-2.5H17M9 8h4.5" />
    <path d="M17 7h2v12.5" />
  </Svg>
)
export const SearchIcon = (p: Props) => (
  <Svg {...p}>
    <circle cx="11" cy="11" r="6" />
    <path d="m20 20-4.5-4.5" />
  </Svg>
)
