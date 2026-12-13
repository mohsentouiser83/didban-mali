import { defineConfig, globalIgnores } from 'eslint/config';
import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTypes from 'eslint-config-next/typescript';

const palette =
  '(bg|text|border|fill|stroke|ring|from|to|via|outline|decoration|divide|shadow)-(red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|slate|gray|zinc|neutral|stone)-[0-9]{2,3}';

// design.md: consume semantic tokens through Tailwind; shared tooltips instead of title.
const designSystemRules = [
  {
    selector: "JSXOpeningElement[name.name=/^[a-z]/] > JSXAttribute[name.name='title']",
    message: 'Native title tooltips are not allowed. Use the shared tooltip primitive.',
  },
  {
    selector: 'Literal[value=/^#[0-9a-fA-F]{3,8}$/]',
    message: 'Hard-coded hex colors are not allowed. Use the design tokens.',
  },
  { selector: `Literal[value=/${palette}/]`, message: 'Use semantic design tokens, not raw palette colors.' },
  { selector: `TemplateElement[value.raw=/${palette}/]`, message: 'Use semantic design tokens, not raw palette colors.' },
];

export default defineConfig([
  ...nextVitals,
  ...nextTypes,
  {
    files: ['components/**/*.{ts,tsx}', 'app/**/*.{ts,tsx}', 'hooks/**/*.{ts,tsx}', 'lib/**/*.{ts,tsx}'],
    rules: { 'no-restricted-syntax': ['error', ...designSystemRules] },
  },
  globalIgnores(['.next/**', 'node_modules/**', 'next-env.d.ts']),
]);
