import { router, Stack, useLocalSearchParams } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { Linking } from 'react-native';

import { api, type ContactDetail } from '@/lib/api';
import { usePoll } from '@/lib/use-poll';
import { Badge, Card, ErrorBox, KIND_LABEL, Row, Screen, STATUS_TONE, T } from '@/components/ui';
import { useTheme } from '@/hooks/use-theme';

export default function ContactScreen() {
  const c = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data: p, error, refreshing, refresh } = usePoll(() => api<ContactDetail>(`/contacts/${id}`));
  const open = (u: string) => WebBrowser.openBrowserAsync(u);

  return (
    <Screen tabs={false} refreshing={refreshing} onRefresh={refresh}>
      <Stack.Screen options={{ title: p?.name ?? '' }} />
      <ErrorBox error={error} />
      {p && (
        <>
          <Card>
            <Row>
              <Badge label={KIND_LABEL[p.kind]} tone="accent" />
              <Badge label={p.status.replace('_', ' ')} tone={STATUS_TONE[p.status] ?? 'neutral'} />
              {p.fit_score != null && <Badge label={`fit ${p.fit_score}`} />}
            </Row>
            <T size={20} bold>{p.name}</T>
            <T muted>{p.role} · {p.org}{p.location ? ` · ${p.location}` : ''}</T>
            {p.email && <T>{p.email}</T>}
            <Row>
              {p.profile_url && <T style={{ color: c.accent }} onPress={() => open(p.profile_url!)}>Profile page</T>}
              {p.linkedin_url && <T style={{ color: c.accent }} onPress={() => Linking.openURL(p.linkedin_url!)}>LinkedIn</T>}
            </Row>
          </Card>
          <Card>
            <T bold>Why</T>
            <T>{p.why}</T>
            {p.extra && <T muted>{p.extra}</T>}
            {p.hook && <T style={{ color: c.accent }} onPress={() => p.hook_url && open(p.hook_url)}>{p.hook}</T>}
          </Card>
          <Card>
            <T bold>Evidence</T>
            {p.evidence.map((e, i) => (
              <T key={i} onPress={() => open(e.source_url)}>• {e.claim} <T style={{ color: c.accent }}>↗</T></T>
            ))}
          </Card>
          <Card>
            <T bold>Messages</T>
            {p.outreach.length === 0 && <T muted>None yet.</T>}
            {p.outreach.map((o) => (
              <Card key={o.id} onPress={() => router.push({ pathname: '/draft/[id]', params: { id: String(o.id) } })}>
                <Row>
                  <Badge label={o.type.replace('_', ' ')} />
                  <Badge label={o.status.replace('_', ' ')} tone={STATUS_TONE[o.status] ?? 'neutral'} />
                  <T size={13} muted>{(o.sent_at ?? o.created_at).slice(0, 10)}</T>
                </Row>
                <T numberOfLines={1}>{o.subject}</T>
              </Card>
            ))}
          </Card>
        </>
      )}
    </Screen>
  );
}
