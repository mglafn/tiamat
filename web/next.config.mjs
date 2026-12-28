/** @type {import('next').NextConfig} */
const nextConfig = {
<<<<<<< Updated upstream:next.config.mjs
  typescript: {
    ignoreBuildErrors: false,
  },
  images: {
    unoptimized: true,
  },
  async rewrites() {
    const apiUrl = process.env.API_URL || process.env.NEXT_PUBLIC_API_URL
    if (!apiUrl) return []
    
    const target = apiUrl.replace(/\/$/, "")
=======
  /**
   * Proxy `/api/v1/*` and `/health` to the FastAPI backend (:8000).
   * Precedence: API_URL -> http://127.0.0.1:8000 in development.
   * Production (`next start`) requires API_URL at build time (`next build`).
   */
  async rewrites() {
    const apiUrl =
      process.env.API_URL || (process.env.NODE_ENV === 'development' ? 'http://127.0.0.1:8000' : '')

    if (!apiUrl) {
      if (process.env.NODE_ENV === 'production') {
        console.warn('[next.config.mjs] API_URL is unset; /api/v1/* and /health rewrites disabled.')
      }
      return []
    }

    const target = apiUrl.replace(/\/$/, '')
>>>>>>> Stashed changes:web/next.config.mjs

    return [
      {
        source: "/api/v1/:path*",
        destination: `${target}/api/v1/:path*`,
      },
      {
        source: "/health",
        destination: `${target}/health`,
      },
    ]
  },
}

export default nextConfig