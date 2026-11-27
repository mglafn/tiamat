import { defineConfig, globalIgnores } from 'eslint/config'
import nextVitals from 'eslint-config-next/core-web-vitals'
import nextTs from 'eslint-config-next/typescript'

const reactHooksPlugin = nextVitals
  .find((config) => config.plugins?.['react-hooks'])
  ?.plugins?.['react-hooks']

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  ...(reactHooksPlugin
    ? [
        {
          plugins: {
            'react-hooks': reactHooksPlugin,
          },
          rules: {
            'react-hooks/set-state-in-effect': 'error',
            'react-hooks/immutability': 'error',
            'react-hooks/exhaustive-deps': 'error',
          },
        },
      ]
    : []),
  globalIgnores([
    '.next/**',
    'out/**',
    'build/**',
    'next-env.d.ts',
    'venv/**',
    '.venv/**',
    'lib/mock-data.ts',
    'components/terminal/methodology-modal.tsx',
    'components/terminal/strategy-lab-modal.tsx',
  ]),
])

export default eslintConfig