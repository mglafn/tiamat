import type { Metadata, Viewport } from 'next'
import { Geist, Geist_Mono } from 'next/font/google'
import './globals.css'

const geistSans = Geist({ subsets: ['latin'], variable: '--font-geist-sans' })
const geistMono = Geist_Mono({ subsets: ['latin'], variable: '--font-geist-mono' })

export const metadata: Metadata = {
  title: 'Tiamat Forecast',
  description:
<<<<<<< Updated upstream:app/layout.tsx
    'Real-time cross-vendor arbitrage order book and XGBoost 7-day price forecasting for secondary-market Magic singles. Powered by DuckDB analytical windowing.',
  generator: 'v0.app',
=======
    'Secondary-market Magic: The Gathering 7-day spike watchlist powered by DuckDB and XGBoost.',
>>>>>>> Stashed changes:web/app/layout.tsx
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
<<<<<<< Updated upstream:app/layout.tsx
    <html lang="en" className={`h-full bg-background ${geistSans.variable} ${geistMono.variable}`}>
      <body className="h-full bg-background text-foreground font-mono antialiased">
        {children}
        {process.env.NODE_ENV === 'production' && <Analytics />}
      </body>
=======
    <html lang="en" className={`h-full bg-background ${geistMono.variable}`}>
      <body className="h-full bg-background text-foreground font-mono antialiased">{children}</body>
>>>>>>> Stashed changes:web/app/layout.tsx
    </html>
  )
}