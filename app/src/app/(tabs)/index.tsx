import { router } from 'expo-router';

import { api, type Event, type Status } from '@/lib/api';
import { usePoll } from '@/lib/use-poll';
import { Badge, Card, ErrorBox, H, Row, Screen, STATUS_TONE, T } from '@/components/ui';
import { useTheme } from '@/hooks/use-theme';

const TASK_LABEL: Record<string, string> = {
  run: 'Run', preflight: 'Preflight', replies: 'Inbox', find_industry: 'Industry search', find_advisor: 'Advisor search',
  find_client: 'Client search', find_professor: 'Professor search', draft: 'Drafting', info_md: 'info.md', summary: 'Summary', sent: 'Sent',
  limit: 'Usage limit', followups: 'Follow-ups', schedule: 'Schedule',
};

function time(ts: string) {
  const d = new Date(ts);
  return d.toLocaleDateString() === new Date().toLocaleDateString()
    ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export default function Feed() {
  const c = useTheme();
  const { data, error, refreshing, refresh } = usePoll(
    async () => {
      const [status, events] = await Promise.all([api<Status>('/status'), api<Event[]>('/events?limit=150')]);
      // tool-level events (each search/fetch) are noise on a phone; keep task updates only
      return { status, events: events.filter((e) => !e.task.startsWith('write:') && TASK_LABEL[e.task] !== undefined) };
    },
    5000,
  );
  const s = data?.status;

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      <H>Feed</H>
      <ErrorBox error={error} />
      {s && (
        <Card onPress={s.pending_drafts ? () => router.push('/approve') : undefined}>
          <Row>
            <Badge label={s.running ? 'running now' : s.paused ? 'schedule paused' : 'idle'} tone={s.running ? 'accent' : s.paused ? 'warn' : 'neutral'} />
            {!s.gmail_connected && <Badge label="Gmail not connected" tone="warn" />}
          </Row>
          <T size={20} bold>{s.pending_drafts} draft{s.pending_drafts === 1 ? '' : 's'} waiting for approval</T>
          <T muted>
            Searches today {s.searches_today}/{s.search_cap}
            {s.last_run ? ` · last run ${s.last_run.id} (${s.last_run.status})` : ''}
          </T>
        </Card>
      )}
      {data?.events.map((e) => (
        <Card key={e.id} style={e.level === 'error' ? { borderColor: c.error } : e.level === 'warn' ? { borderColor: c.warn } : undefined}>
          <Row>
            <T size={13} bold muted>{TASK_LABEL[e.task] ?? e.task}</T>
            <T size={13} muted>{time(e.ts)}</T>
            {e.level !== 'info' && <Badge label={e.level} tone={e.level === 'error' ? 'error' : 'warn'} />}
            {e.task === 'summary' && e.run_id && <Badge label={e.run_id} tone={STATUS_TONE.completed} />}
          </Row>
          <T>{e.message}</T>
        </Card>
      ))}
      {data && data.events.length === 0 && <T muted>No activity yet. The first run starts at 9:00.</T>}
    </Screen>
  );
}
