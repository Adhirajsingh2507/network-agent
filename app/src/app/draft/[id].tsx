import * as Clipboard from 'expo-clipboard';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useEffect, useState } from 'react';
import { Alert, Linking, TextInput } from 'react-native';

import { api, cvUrl, type Draft } from '@/lib/api';
import { Badge, Btn, Card, ErrorBox, KIND_LABEL, Row, Screen, T } from '@/components/ui';
import { useTheme } from '@/hooks/use-theme';

export default function DraftScreen() {
  const c = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [d, setD] = useState<Draft | null>(null);
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api<Draft>(`/outreach/${id}`)
      .then((x) => {
        setD(x);
        setSubject(x.subject);
        setBody(x.body);
      })
      .catch((e) => setError(e.message));
  }, [id]);

  if (!d) return <Screen tabs={false}><ErrorBox error={error} />{!error && <T muted>Loading…</T>}</Screen>;

  const note = d.channel === 'linkedin_note';
  const editable = d.status === 'draft_ready';
  const dirty = subject !== d.subject || body !== d.body;

  async function save() {
    if (dirty) await api(`/outreach/${id}`, { method: 'PATCH', body: { subject, body } });
  }

  async function run(name: string, fn: () => Promise<void>) {
    setBusy(name);
    try {
      await fn();
    } catch (e) {
      Alert.alert('Failed', (e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const send = () =>
    Alert.alert(
      note ? 'Mark as sent?' : 'Send this email?',
      note ? `Only do this after you sent the note to ${d.name} on LinkedIn.` : `To ${d.email}\nwith ${(d.attachments ?? []).length} attachment(s).`,
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: note ? 'Yes, I sent it' : 'Send',
          onPress: () =>
            run('send', async () => {
              await save();
              await api(`/outreach/${id}/approve`, { method: 'POST' });
              router.back();
            }),
        },
      ],
    );

  const skip = () =>
    Alert.alert('Skip this draft?', d.type === 'initial' ? `${d.name} will not be contacted.` : 'The draft is discarded.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Skip', style: 'destructive', onPress: () => run('skip', async () => { await api(`/outreach/${id}/skip`, { method: 'POST', body: {} }); router.back(); }) },
    ]);

  const input = { color: c.text, borderColor: c.border, borderWidth: 1, borderRadius: 10, padding: 12 } as const;

  return (
    <Screen tabs={false}>
      <Stack.Screen options={{ title: d.name }} />
      <ErrorBox error={error} />
      <Card>
        <Row>
          <Badge label={KIND_LABEL[d.kind]} tone="accent" />
          {d.fit_score != null && <Badge label={`fit ${d.fit_score}`} />}
          {d.type !== 'initial' && <Badge label={d.type === 'reply' ? 'reply suggestion' : 'follow-up'} tone="ok" />}
        </Row>
        <T size={18} bold>{d.name}</T>
        <T muted>{d.role} · {d.org}</T>
        {d.why && <T>{d.why}</T>}
        {d.hook && <T muted>Hook: <T style={{ color: c.accent }} onPress={() => d.hook_url && WebBrowser.openBrowserAsync(d.hook_url)}>{d.hook}</T></T>}
        {d.extra && <T muted>{d.extra}</T>}
        {note ? (
          d.linkedin_url && <T style={{ color: c.accent }} onPress={() => Linking.openURL(d.linkedin_url!)}>Open LinkedIn profile</T>
        ) : (
          <T muted>
            To {d.email}
            {d.email_source_url && <T style={{ color: c.accent }} onPress={() => WebBrowser.openBrowserAsync(d.email_source_url!)}> (source)</T>}
          </T>
        )}
      </Card>

      {!note && (
        <TextInput style={[input, { fontWeight: '600' }]} value={subject} onChangeText={setSubject} editable={editable} accessibilityLabel="Subject" />
      )}
      <TextInput style={[input, { minHeight: 280, textAlignVertical: 'top' }]} value={body} onChangeText={setBody} editable={editable} multiline accessibilityLabel="Message" />
      {note && <T muted size={13}>{body.length}/300 characters</T>}

      {!note && (d.attachments?.length ?? 0) > 0 && (
        <Card>
          <T bold>Attachments</T>
          {d.attachments!.map((a) => <T key={a} muted>📎 {a}</T>)}
          {d.cv_path && <Btn kind="secondary" title="View tailored CV" onPress={async () => { const u = await cvUrl(d.id); if (u) WebBrowser.openBrowserAsync(u); }} />}
        </Card>
      )}

      {editable && (
        <>
          {note && <Btn kind="secondary" title="Copy note" onPress={async () => { await Clipboard.setStringAsync(body); Alert.alert('Copied', 'Paste it into the LinkedIn connection request.'); }} />}
          {dirty && <Btn kind="secondary" title="Save edits" busy={busy === 'save'} onPress={() => run('save', async () => { await save(); setD({ ...d, subject, body }); })} />}
          <Btn title={note ? "I've sent it on LinkedIn" : 'Approve & send'} busy={busy === 'send'} onPress={send} />
          <Btn kind="danger" title="Skip" busy={busy === 'skip'} onPress={skip} />
        </>
      )}
      {!editable && <Badge label={d.status} />}
    </Screen>
  );
}
