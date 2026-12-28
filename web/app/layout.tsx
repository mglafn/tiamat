import type { Metadata, Viewport } from 'next'
import { Geist_Mono } from 'next/font/google'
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
      <body className="h-full bg-background text-foreground font-mono antialiased">{children}</body>
    </html>
  )
}
