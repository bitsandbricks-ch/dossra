/**
 * Dossra's look on top of the shared BitsAndBricks theme (@bitsandbricks/ui).
 *
 * Brand guide: Planblau is what you can do (buttons, links, the active section); Waldgrün is where
 * you are or what is applied (title mark, filter chips, selected rows, project numbers). Light mode only. The colours below are the only Dossra-specific values;
 * everything else comes from @bitsandbricks/tokens. Soft look: 8 px corners on buttons and inputs.
 */
import { createBnbTheme } from '@bitsandbricks/ui';

export const PLANBLAU = '#1f3a5f';
export const PLANBLAU_DARK = '#8fb3e3'; // kept for the dark theme (backlog)
export const WALDGRUEN = '#2d5a3d';
export const INK = '#18181b';

export const theme = createBnbTheme({
  accent: { light: PLANBLAU, dark: PLANBLAU_DARK },
  // @fontsource names the family "Geist Sans"; "Geist" is there for a system-installed copy.
  fonts: {
    sans: '"Geist Sans", "Geist", ui-sans-serif, system-ui, sans-serif',
    mono: '"Geist Mono", ui-monospace, "SFMono-Regular", monospace',
    headings: '"Geist Sans", "Geist", ui-sans-serif, system-ui, sans-serif',
  },
  overrides: {
    defaultRadius: 'md',
    radius: { xs: '4px', sm: '6px', md: '8px', lg: '12px', xl: '16px' },
  },
});
