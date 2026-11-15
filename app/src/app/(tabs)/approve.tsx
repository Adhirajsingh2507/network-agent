import { router } from 'expo-router';

import { api, type Draft } from '@/lib/api';
import { usePoll } from '@/lib/use-poll';
import { Badge, Card, ErrorBox, H, KIND_LABEL, Row, Screen, T } from '@/components/ui';

const TYPE_LABEL = { initial: 'First message', follow_up: 'Follow-up', reply: 'Reply suggestion' } as const;

export default function Approve() {
  const { data, error, refreshing, refresh } = usePoll(() => api<Draft[]>('/outreach?status=draft_ready'), 15000);

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      <H>Approve</H>
      <ErrorBox error={error} />
      {data?.length === 0 && <T muted>Nothing to review. New drafts arrive after each daily run.</T>}
      {data?.map((d) => (
        <Card key={d.id} onPress={() => router.push({ pathname: '/draft/[id]', params: { id: String(d.id) } })}>
          <Row>
            <Badge label={KIND_LABEL[d.kind]} tone="accent" />
            <Badge label={d.channel === 'linkedin_note' ? 'LinkedIn note' : TYPE_LABEL[d.type]} tone={d.type === 'reply' ? 'ok' : 'neutral'} />
            {d.fit_score != null && <T size={13} muted>fit {d.fit_score}</T>}
          </Row>
          <T size={17} bold>{d.name}</T>
          <T muted>{d.role} · {d.org}</T>
          <T numberOfLines={2}>{d.subject}</T>
        </Card>
      ))}
    </Screen>
  );
}
