import { Platform } from 'react-native';

export const Colors = {
  light: {
    text: '#11181C',
    background: '#F7F7F8',
    backgroundElement: '#FFFFFF',
    backgroundSelected: '#E6E8EB',
    textSecondary: '#60646C',
    border: '#DFE1E5',
    accent: '#1F6FEB',
    onAccent: '#FFFFFF',
    ok: '#1A7F37',
    warn: '#9A6700',
    error: '#CF222E',
  },
  dark: {
    text: '#ECEDEE',
    background: '#0D0F12',
    backgroundElement: '#17191D',
    backgroundSelected: '#262A30',
    textSecondary: '#A1A7B0',
    border: '#2B3036',
    accent: '#4C8DFF',
    onAccent: '#FFFFFF',
    ok: '#3FB950',
    warn: '#D29922',
    error: '#F85149',
  },
} as const;

export type ThemeColor = keyof typeof Colors.light & keyof typeof Colors.dark;

export const Fonts = Platform.select({
  ios: { sans: 'system-ui', serif: 'ui-serif', rounded: 'ui-rounded', mono: 'ui-monospace' },
  default: { sans: 'normal', serif: 'serif', rounded: 'normal', mono: 'monospace' },
  web: { sans: 'var(--font-display)', serif: 'var(--font-serif)', rounded: 'var(--font-rounded)', mono: 'var(--font-mono)' },
});

export const Spacing = { half: 2, one: 4, two: 8, three: 16, four: 24, five: 32, six: 64 } as const;

export const BottomTabInset = Platform.select({ ios: 50, android: 80 }) ?? 0;
export const MaxContentWidth = 800;
