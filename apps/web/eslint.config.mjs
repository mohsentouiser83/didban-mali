import { defineConfig, globalIgnores } from 'eslint/config';
import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTypes from 'eslint-config-next/typescript';

const palette =
  '(bg|text|border|fill|stroke|ring|from|to|via|outline|decoration|divide|shadow)-(red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|slate|gray|zinc|neutral|stone)-[0-9]{2,3}';

const designSystemRules = [
  {
    selector: "JSXOpeningElement[name.name=/^([a-z]|Button$|ButtonLink$)/] > JSXAttribute[name.name='title']",
    message: 'Native title tooltips are not allowed. Use Tooltip/ActionTooltip, Hint or TruncatedText from components/ui/tooltip.',
  },
  {
    selector: 'Literal[value=/^#[0-9a-fA-F]{3,8}$/]',
    message: 'Hard-coded hex colors are not allowed. Use theme tokens (var(--chart-*), success, warning, danger, analytical, ...).',
  },
  {
    selector: `Literal[value=/${palette}/]`,
    message: 'Raw Tailwind palette colors are not allowed. Use semantic theme tokens (success, warning, danger, analytical, primary, muted).',
  },
  {
    selector: `TemplateElement[value.raw=/${palette}/]`,
    message: 'Raw Tailwind palette colors are not allowed. Use semantic theme tokens (success, warning, danger, analytical, primary, muted).',
  },
];

export default defineConfig([
  ...nextVitals,
  ...nextTypes,
  {
    files: ['components/**/*.{ts,tsx}', 'app/**/*.{ts,tsx}', 'hooks/**/*.{ts,tsx}'],
    ignores: ['**/*.test.{ts,tsx}'],
    rules: { 'no-restricted-syntax': ['error', ...designSystemRules] },
  },
  globalIgnores(['.next*/**', 'node_modules/**', 'next-env.d.ts']),
]);
