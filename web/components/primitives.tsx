interface SegmentedOption<T extends string | number> {
  value: T
  label: string
}

type SegmentedInactiveTone = 'default' | 'dim'

const INACTIVE_TONE_CLASS: Record<SegmentedInactiveTone, string> = {
  default: 'text-muted-foreground hover:bg-surface-2',
  dim: 'text-dim hover:text-foreground',
}

interface SegmentedControlProps<T extends string | number> {
  options: readonly SegmentedOption<T>[]
  value: T
  onChange: (value: T) => void
  inactiveTone?: SegmentedInactiveTone
  buttonClassName?: string
  activeClassName?: string
}

export function SegmentedControl<T extends string | number>({
  options,
  value,
  onChange,
  inactiveTone = 'default',
  buttonClassName,
  activeClassName,
}: SegmentedControlProps<T>) {
  return (
    <div className="flex overflow-hidden rounded-sm border border-border">
      {options.map((opt) => {
        const active = opt.value === value
        const btnClass = [
          'px-2 py-1 text-xs transition-colors',
          buttonClassName,
          active
            ? ['bg-accent font-semibold text-accent-foreground', activeClassName]
                .filter(Boolean)
                .join(' ')
            : INACTIVE_TONE_CLASS[inactiveTone],
        ]
          .filter(Boolean)
          .join(' ')
        return (
          <button
            key={String(opt.value)}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(opt.value)}
            className={btnClass}
          >
            {opt.label}
          </button>
        )
      })}
    </div>
  )
}
