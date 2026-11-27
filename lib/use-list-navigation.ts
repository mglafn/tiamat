import { useState, type KeyboardEvent } from 'react'

interface UseListNavigationOptions {
  onSelect: (index: number) => void
  onEscape: () => void
  ignoreIme?: boolean
}

export function useListNavigation(
  itemCount: number,
  { onSelect, onEscape, ignoreIme = false }: UseListNavigationOptions
) {
  const [rawActiveIndex, setActiveIndex] = useState(0)
  const maxIndex = Math.max(0, itemCount - 1)
  const activeIndex = itemCount > 0 ? Math.min(rawActiveIndex, maxIndex) : 0

  const onKeyDown = (e: KeyboardEvent) => {
    if (ignoreIme && (e.nativeEvent.isComposing || e.keyCode === 229)) return

    if (e.key === 'Escape') {
      onEscape()
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIndex((prev) => Math.min(Math.min(prev, maxIndex) + 1, maxIndex))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIndex((prev) => Math.max(Math.min(prev, maxIndex) - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (itemCount > 0) {
        onSelect(activeIndex)
      }
    }
  }

  return { activeIndex, setActiveIndex, onKeyDown }
}