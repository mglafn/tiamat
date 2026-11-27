import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

interface PanelHeaderProps {
  title: string
  icon?: ReactNode
  right?: ReactNode
}

export function PanelHeader({ title, icon, right }: PanelHeaderProps) {
  return (
    <div className="flex items-center justify-between border-b border-border-strong bg-surface px-3 py-1.5">
      <div className="flex items-center gap-2">
        {icon}
        <h2 className="text-[11px] font-semibold uppercase tracking-widest text-foreground">
          {title}
        </h2>
      </div>
      {right}
    </div>
  )
}

export interface SegmentedOption<T extends string | number> {
  value: T
  label: string
}

export type SegmentedInactiveTone = 'book' | 'dim' | 'muted'

const INACTIVE_TONE_CLASS: Record<SegmentedInactiveTone, string> = {
  book: 'text-muted-foreground hover:bg-surface-2',
  dim: 'text-dim hover:text-foreground',
  muted: 'text-dim hover:text-muted-foreground',
}

interface SegmentedControlProps<T extends string | number> {
  options: readonly SegmentedOption<T>[]
  value: T
  onChange: (value: T) => void
  inactiveTone?: SegmentedInactiveTone
  className?: string
  buttonClassName?: string
  activeClassName?: string
}

export function SegmentedControl<T extends string | number>({
  options,
  value,
  onChange,
  inactiveTone = 'book',
  className,
  buttonClassName,
  activeClassName,
}: SegmentedControlProps<T>) {
  return (
    <div className={cn('flex overflow-hidden rounded-sm border border-border', className)}>
      {options.map((opt) => {
        const active = opt.value === value
        return (
          <button
            key={String(opt.value)}
            type="button"
            onClick={() => onChange(opt.value)}
            className={cn(
              'px-1.5 py-0.5 transition-colors',
              buttonClassName,
              active
                ? cn('bg-accent font-semibold text-accent-foreground', activeClassName)
                : INACTIVE_TONE_CLASS[inactiveTone]
            )}
          >
            {opt.label}
          </button>
        )
      })}
    </div>
  )
}