'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useHealth } from '@/lib/hooks'

export function StatusBar() {
  const pathname = usePathname()
  const { data: health } = useHealth()

  const isOffline = health?.status === 'offline'
  const isDegraded = health?.status === 'degraded'
  const isStale = health?.status === 'healthy' && Boolean(health.snapshot_stale)

  const warningText = isOffline
    ? 'API offline'
    : isDegraded
      ? 'Watchlist unavailable'
      : isStale
        ? 'Data stale'
        : null
  const warningTone = isOffline
    ? 'border-down/40 bg-down/10 text-down'
    : 'border-warn/40 bg-warn/10 text-warn'

  const navItems = [
    { href: '/', label: 'Watchlist', active: pathname === '/' },
    { href: '/model', label: 'Model', active: pathname.startsWith('/model') },
  ]

  return (
    <header className="sticky top-0 z-20 flex h-11 shrink-0 items-center gap-4 border-b border-border-strong bg-surface px-4">
      <span className="text-sm font-bold tracking-widest text-foreground">TIAMAT</span>

      <nav className="flex items-center gap-1" aria-label="Primary navigation">
        {navItems.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            aria-current={item.active ? 'page' : undefined}
            className={`rounded-sm px-2.5 py-1 text-sm transition-colors ${
              item.active
                ? 'bg-surface-2 font-semibold text-accent'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            {item.label}
          </Link>
        ))}
      </nav>

      <div className="ml-auto flex items-center gap-3">
        {warningText && (
          <span
            role="status"
            className={`rounded-sm border px-2 py-0.5 text-xs font-medium ${warningTone}`}
          >
            {warningText}
          </span>
        )}
        {health?.snapshot_date && (
          <span className="tabular-nums text-xs text-muted-foreground sm:text-sm">
            Data:{' '}
            <span className={isStale ? 'font-medium text-warn' : 'text-foreground'}>
              {health.snapshot_date}
            </span>
          </span>
        )}
      </div>
    </header>
  )
}
