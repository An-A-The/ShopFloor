import type { SVGProps } from 'react'

type P = SVGProps<SVGSVGElement>

const base = (props: P) => ({
  width: 16, height: 16, viewBox: '0 0 16 16',
  fill: 'none', stroke: 'currentColor', strokeWidth: 1.5,
  strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const,
  ...props,
})

export function IconGrid(p: P) {
  return (
    <svg {...base(p)}>
      <rect x="2" y="2" width="5" height="5" rx="1"/>
      <rect x="9" y="2" width="5" height="5" rx="1"/>
      <rect x="2" y="9" width="5" height="5" rx="1"/>
      <rect x="9" y="9" width="5" height="5" rx="1"/>
    </svg>
  )
}

export function IconFactory(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M2 13V8l4-3v3l4-3v3l3-2v7"/>
      <line x1="2" y1="13" x2="13" y2="13"/>
    </svg>
  )
}

export function IconShield(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M8 2l5 2.5v3.5c0 2.8-2 4.8-5 6-3-1.2-5-3.2-5-6V4.5L8 2z"/>
      <path d="M5.5 8l2 2 3-3"/>
    </svg>
  )
}

export function IconBarChart(p: P) {
  return (
    <svg {...base(p)}>
      <rect x="2" y="9" width="3" height="4" rx="0.5"/>
      <rect x="6.5" y="5.5" width="3" height="7.5" rx="0.5"/>
      <rect x="11" y="2.5" width="3" height="10.5" rx="0.5"/>
    </svg>
  )
}

export function IconLightning(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M9.5 2L4 9h5l-2.5 5L14 7H9L11.5 2z" fill="currentColor" stroke="none"/>
    </svg>
  )
}

export function IconPulse(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M1 8h3l2-4 2 8 2-4 2 2h3"/>
    </svg>
  )
}

export function IconBell(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M5.5 12.5a2.5 2.5 0 005 0"/>
      <path d="M3.5 11c0-3.5 1-5.5 4.5-5.5S12.5 7.5 12.5 11H3.5z"/>
      <line x1="8" y1="2" x2="8" y2="4"/>
    </svg>
  )
}

export function IconTimeline(p: P) {
  return (
    <svg {...base(p)}>
      <line x1="1" y1="8" x2="15" y2="8"/>
      <circle cx="4" cy="8" r="1.75" fill="currentColor" stroke="none"/>
      <circle cx="8" cy="8" r="1.75" fill="currentColor" stroke="none"/>
      <circle cx="12" cy="8" r="1.75" fill="currentColor" stroke="none"/>
    </svg>
  )
}

export function IconHandover(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M2 5h8M7 2l3 3-3 3"/>
      <path d="M14 11H6M6 8l-3 3 3 3"/>
    </svg>
  )
}

export function IconPlay(p: P) {
  return (
    <svg {...base(p)}>
      <circle cx="8" cy="8" r="6"/>
      <path d="M6.5 5.5l5 2.5-5 2.5V5.5z" fill="currentColor" stroke="none"/>
    </svg>
  )
}

export function IconWarning(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M8 2.5L14.5 13H1.5L8 2.5z"/>
      <line x1="8" y1="6.5" x2="8" y2="9.5"/>
      <circle cx="8" cy="11.5" r="0.75" fill="currentColor" stroke="none"/>
    </svg>
  )
}

export function IconSearch(p: P) {
  return (
    <svg {...base(p)}>
      <circle cx="6.5" cy="6.5" r="4.5"/>
      <line x1="10" y1="10" x2="14" y2="14"/>
    </svg>
  )
}

export function IconDowntime(p: P) {
  return (
    <svg {...base(p)}>
      <circle cx="8" cy="8" r="6"/>
      <polyline points="8,4.5 8,8 10.5,10.5"/>
    </svg>
  )
}

export function IconWrench(p: P) {
  return (
    <svg {...base(p)}>
      <path d="M13.5 2.5a3 3 0 00-4 4L3 13a1.4 1.4 0 002 2l6.5-6.5a3 3 0 004-4l-2 2-1.5-1.5 2-2z"/>
    </svg>
  )
}
