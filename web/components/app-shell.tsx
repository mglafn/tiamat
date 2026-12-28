'use client'

import type { ReactNode } from 'react'
import { SWRConfig } from 'swr'
import { ApiError } from '@/lib/api-client'
import { StatusBar } from './status-bar'

function shouldRetryOnError(err: unknown): boolean {
  return !(err instanceof ApiError && err.status >= 400 && err.status < 500)
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <SWRConfig value={{ revalidateOnFocus: false, shouldRetryOnError }}>
      <div className="grid-scan flex min-h-dvh flex-col bg-background text-foreground">
        <StatusBar />
        <div className="flex min-h-0 flex-1 flex-col">{children}</div>
      </div>
    </SWRConfig>
  )
}
