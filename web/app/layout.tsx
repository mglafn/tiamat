import type { Metadata, Viewport } from 'next'
import { Geist_Mono } from 'next/font/google'
import { AppShell } from '@/components/app-shell'
import './globals.css'

const geistMono = Geist_Mono({ subsets: ['latin'], variable: '--font-geist-mono' })

export const metadata: Metadata = {
  title: 'Tiamat Forecast',
  description:
    'Secondary-market Magic: The Gathering 7-day spike watchlist powered by DuckDB and XGBoost.',
}

export const viewport: Viewport = {
  colorScheme: 'dark',
  themeColor: '#06080c',
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html lang="en" className={`h-full bg-background ${geistMono.variable}`}>
      <body className="min-h-full bg-background font-mono text-sm text-foreground antialiased">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  )
}
