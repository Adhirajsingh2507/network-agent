import { useEffect, useState } from 'react';
import { Alert, Switch, TextInput } from 'react-native';

import { api, loadConfig, saveConfig, type Run, type Settings, type Status } from '@/lib/api';
import { registerForPush } from '@/lib/push';
import { usePoll } from '@/lib/use-poll';
import { Badge, Btn, Card, ErrorBox, H, Row, Screen, STATUS_TONE, T } from '@/components/ui';
import { useTheme } from '@/hooks/use-theme';

const NUMBERS: { key: keyof Settings; label: string }[] = [
  { key: 'industry_max', label: 'Industry people / day' },
  { key: 'advisor_max', label: 'Advisors / day' },
  { key: 'professor_max', label: 'Professors / day' },
  { key: 'fit_min', label: 'Minimum fit score' },
  { key: 'follow_up_days', label: 'Follow-up after (days)' },
  { key: 'search_monthly_quota', label: 'Searches / month' },
  { key: 'max_runtime_min', label: 'Max run minutes' },
];

export default function RunTab() {
  const c = useTheme();
  const { data, error, refreshing, refresh } = usePoll(async () => {
    const [status, settings, runs] = await Promise.all([api<Status>('/status'), api<Settings>('/settings'), api<Run[]>('/runs')]);
    return { status, settings, runs };
  }, 10000);
  const [busy, setBusy] = useState<string | null>(null);
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    loadConfig().then((cfg) => {
      if (cfg) {
        setUrl(cfg.url);
        setToken(cfg.token);
      }
    });
  }, []);

  async function act(name: string, fn: () => Promise<unknown>) {
    setBusy(name);
    try {
      await fn();
      await refresh();
    } catch (e) {
      Alert.alert('Failed', (e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const input = { color: c.text, borderColor: c.border, borderWidth: 1, borderRadius: 10, padding: 10, minHeight: 44 } as const;

  return (
    <Screen refreshing={refreshing} onRefresh={refresh}>
      <H>Run</H>
      <ErrorBox error={error} />
      {data && (
        <>
          <Card>
            <Row>
              <Badge label={data.status.running ? 'running now' : 'idle'} tone={data.status.running ? 'accent' : 'neutral'} />
              <T muted>Searches today {data.status.searches_today}/{data.status.search_cap}</T>
            </Row>
            <Btn
              title={data.status.running ? 'Run in progress…' : 'Run now'}
              disabled={data.status.running}
              busy={busy === 'run'}
              onPress={() => act('run', () => api('/runs', { method: 'POST' }))}
            />
            <Row>
              <Switch
                value={!data.settings.paused}
                onValueChange={(on) => act('pause', () => api('/settings', { method: 'PATCH', body: { paused: !on } }))}
                accessibilityLabel="Daily schedule"
              />
              <T>Daily 9:00 run {data.settings.paused ? 'paused' : 'on'}</T>
            </Row>
          </Card>

          <Card>
            <T bold>Limits</T>
            {NUMBERS.map(({ key, label }) => (
              <Row key={key}>
                <T style={{ flex: 1 }}>{label}</T>
                <TextInput
                  style={[input, { width: 80, textAlign: 'center' }]}
                  keyboardType="number-pad"
                  defaultValue={String(data.settings[key])}
                  accessibilityLabel={label}
                  onEndEditing={(e) => {
                    const v = parseInt(e.nativeEvent.text, 10);
                    if (!Number.isNaN(v) && v !== data.settings[key]) act(key, () => api('/settings', { method: 'PATCH', body: { [key]: v } }));
                  }}
                />
              </Row>
            ))}
          </Card>

          <Card>
            <T bold>Recent runs</T>
            {data.runs.length === 0 && <T muted>None yet.</T>}
            {data.runs.slice(0, 10).map((r) => (
              <Row key={r.id}>
                <T style={{ flex: 1 }}>{r.id}</T>
                <Badge label={r.status} tone={STATUS_TONE[r.status] ?? 'neutral'} />
              </Row>
            ))}
          </Card>
        </>
      )}

      <Card>
        <T bold>Connection</T>
        <T muted size={13}>Server = the laptop&apos;s Tailscale HTTPS address (from `tailscale serve`). Token = NA_API_TOKEN in .env.</T>
        <TextInput style={input} placeholder="https://laptop.tailnet.ts.net" placeholderTextColor={c.textSecondary}
          autoCapitalize="none" autoCorrect={false} keyboardType="url" value={url} onChangeText={setUrl} accessibilityLabel="Server URL" />
        <TextInput style={input} placeholder="API token" placeholderTextColor={c.textSecondary}
          autoCapitalize="none" autoCorrect={false} secureTextEntry value={token} onChangeText={setToken} accessibilityLabel="API token" />
        <Btn
          title="Save & connect"
          busy={busy === 'cfg'}
          onPress={() =>
            act('cfg', async () => {
              await saveConfig({ url, token });
              await api('/status');
              setMsg(await registerForPush());
            })
          }
        />
        {msg && <T muted>{msg}</T>}
      </Card>
    </Screen>
  );
}
