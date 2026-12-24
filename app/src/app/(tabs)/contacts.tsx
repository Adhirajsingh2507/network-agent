import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable } from 'react-native';

import { api, type Kind, type Person } from '@/lib/api';
import { usePoll } from '@/lib/use-poll';
import { Badge, Card, ErrorBox, H, KIND_LABEL, Row, Screen, STATUS_TONE, T } from '@/components/ui';
import { useTheme } from '@/hooks/use-theme';

const FILTERS: (Kind | 'all')[] = ['all', 'client', 'industry', 'advisor', 'professor'];

export default function Contacts() {
  const c = useTheme();
  const [kind, setKind] = useState<Kind | 'all'>('all');
  const { data, error, refreshing, refresh } = usePoll(() => api<Person[]>('/contacts'));
  const list = data?.filter((p) => kind === 'all' || p.kind === kind) ?? [];

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      <H>Contacts</H>
      <Row>
        {FILTERS.map((f) => (
          <Pressable
            key={f}
            onPress={() => setKind(f)}
            accessibilityRole="button"
            accessibilityState={{ selected: kind === f }}
            style={{ paddingHorizontal: 14, paddingVertical: 8, borderRadius: 999, backgroundColor: kind === f ? c.accent : c.backgroundSelected }}>
            <T size={14} style={{ color: kind === f ? c.onAccent : c.text }}>
              {f === 'all' ? 'All' : KIND_LABEL[f]}
              {data ? ` ${f === 'all' ? data.length : data.filter((p) => p.kind === f).length}` : ''}
            </T>
          </Pressable>
        ))}
      </Row>
      <ErrorBox error={error} />
      {data && list.length === 0 && <T muted>No contacts yet.</T>}
      {list.map((p) => (
        <Card key={p.id} onPress={() => router.push({ pathname: '/contact/[id]', params: { id: p.id } })}>
          <Row>
            <Badge label={p.status.replace('_', ' ')} tone={STATUS_TONE[p.status] ?? 'neutral'} />
            <T size={13} muted>{KIND_LABEL[p.kind]}{p.fit_score != null ? ` · fit ${p.fit_score}` : ''}</T>
          </Row>
          <T size={17} bold>{p.name}</T>
          <T muted numberOfLines={1}>{p.role} · {p.org}</T>
        </Card>
      ))}
    </Screen>
  );
}
