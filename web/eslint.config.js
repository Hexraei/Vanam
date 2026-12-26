import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import tseslint from 'typescript-eslint'

export default tseslint.config(
  { ignores: ['node_modules', 'dist', 'playwright-report', 'test-results', '../src/vanam/web/static', 'src/api/schema.d.ts', 'e2e-tools'] },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    plugins: { 'react-hooks': reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      'no-restricted-syntax': ['error', {
        selector: "JSXAttribute[name.name='style']",
        message: 'CSP forbids inline styles; use CSS classes.',
      }],
    },
  },
  { files: ['**/*.{js,mjs}'], extends: [js.configs.recommended],
    languageOptions: { globals: globals.node } },
)
