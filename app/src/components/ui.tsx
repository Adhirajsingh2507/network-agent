import { type ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  type TextProps,
  View,
  type ViewStyle,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { BottomTabInset, Spacing } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';

export function Screen({ children, refreshing, onRefresh, tabs = true }: {
  children: ReactNode; refreshing?: boolean; onRefresh?: () => void; tabs?: boolean;
}) {
  const c = useTheme();
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.background }} edges={tabs ? ['top'] : []}>
      <ScrollView
        contentContainerStyle={{ padding: Spacing.three, gap: Spacing.three, paddingBottom: (tabs ? BottomTabInset : 0) + Spacing.four }}
        keyboardShouldPersistTaps="handled"
        refreshControl={onRefresh ? <RefreshControl refreshing={!!refreshing} onRefresh={onRefresh} /> : undefined}>
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function T({ style, muted, size = 15, bold, ...p }: TextProps & { muted?: boolean; size?: number; bold?: boolean }) {
  const c = useTheme();
  return (
    <Text
      {...p}
      style={[{ color: muted ? c.textSecondary : c.text, fontSize: size, fontWeight: bold ? '600' : '400', lineHeight: size * 1.38 }, style]}
    />
  );
}

export function H({ children }: { children: ReactNode }) {
  return <T size={26} bold style={{ marginTop: Spacing.two }}>{children}</T>;
}

export function Card({ children, onPress, style }: { children: ReactNode; onPress?: () => void; style?: ViewStyle }) {
  const c = useTheme();
  const box: ViewStyle = { backgroundColor: c.backgroundElement, borderColor: c.border, borderWidth: StyleSheet.hairlineWidth, borderRadius: 14, padding: Spacing.three, gap: Spacing.one };
  if (!onPress) return <View style={[box, style]}>{children}</View>;
  return (
    <Pressable onPress={onPress} style={({ pressed }) => [box, style, pressed && { opacity: 0.7 }]} accessibilityRole="button">
      {children}
    </Pressable>
  );
}

export function Btn({ title, onPress, kind = 'primary', busy, disabled }: {
  title: string; onPress: () => void; kind?: 'primary' | 'secondary' | 'danger'; busy?: boolean; disabled?: boolean;
}) {
  const c = useTheme();
  const bg = kind === 'primary' ? c.accent : kind === 'danger' ? c.error : c.backgroundSelected;
  const fg = kind === 'secondary' ? c.text : c.onAccent;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || busy}
      accessibilityRole="button"
      style={({ pressed }) => [{ backgroundColor: bg, borderRadius: 12, paddingVertical: 13, paddingHorizontal: 16, alignItems: 'center', minHeight: 48, justifyContent: 'center', opacity: disabled ? 0.45 : pressed ? 0.8 : 1 }]}>
      {busy ? <ActivityIndicator color={fg} /> : <T bold style={{ color: fg }}>{title}</T>}
    </Pressable>
  );
}

export function Badge({ label, tone = 'neutral' }: { label: string; tone?: 'neutral' | 'ok' | 'warn' | 'error' | 'accent' }) {
  const c = useTheme();
  const col = tone === 'neutral' ? c.textSecondary : tone === 'accent' ? c.accent : c[tone];
  return (
    <View style={{ alignSelf: 'flex-start', borderColor: col, borderWidth: 1, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 1 }}>
      <T size={12} style={{ color: col }}>{label}</T>
    </View>
  );
}

export function Row({ children, gap = Spacing.two }: { children: ReactNode; gap?: number }) {
  return <View style={{ flexDirection: 'row', alignItems: 'center', gap, flexWrap: 'wrap' }}>{children}</View>;
}

export function ErrorBox({ error }: { error: string | null }) {
  const c = useTheme();
  if (!error) return null;
  return (
    <Card style={{ borderColor: c.error }}>
      <T style={{ color: c.error }}>{error}</T>
    </Card>
  );
}

export const STATUS_TONE: Record<string, 'neutral' | 'ok' | 'warn' | 'error' | 'accent'> = {
  researched: 'neutral', draft_ready: 'accent', sent: 'ok', followed_up: 'ok', replied: 'ok',
  bounced: 'error', skipped: 'neutral', completed: 'ok', running: 'accent', limit: 'warn', failed: 'error',
};

export const KIND_LABEL = { industry: 'Industry', advisor: 'Advisor', client: 'Client', professor: 'Professor' } as const;
