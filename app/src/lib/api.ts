import * as SecureStore from 'expo-secure-store';

export type Config = { url: string; token: string };

let cached: Config | null = null;

export async function loadConfig(): Promise<Config | null> {
  if (cached) return cached;
  const raw = await SecureStore.getItemAsync('na_config');
  cached = raw ? (JSON.parse(raw) as Config) : null;
  return cached;
}

export async function saveConfig(c: Config): Promise<void> {
  cached = { url: c.url.trim().replace(/\/+$/, ''), token: c.token.trim() };
  await SecureStore.setItemAsync('na_config', JSON.stringify(cached));
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const c = await loadConfig();
  if (!c) throw new ApiError(0, 'Not connected. Set the server URL and token on the Run tab.');
  let res: Response;
  try {
    res = await fetch(c.url + path, {
      method: init.method ?? 'GET',
      headers: { Authorization: `Bearer ${c.token}`, 'Content-Type': 'application/json' },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch {
    throw new ApiError(0, 'Laptop unreachable. Is Tailscale on and the laptop awake?');
  }
  if (!res.ok) {
    let msg = `${res.status}`;
    try {
      msg = (await res.json()).detail ?? msg;
    } catch {}
    throw new ApiError(res.status, String(msg));
  }
  return (await res.json()) as T;
}

export async function cvUrl(outreachId: number): Promise<string | null> {
  const c = await loadConfig();
  return c ? `${c.url}/outreach/${outreachId}/cv?token=${encodeURIComponent(c.token)}` : null;
}

// ---- types (mirror agent/api.py) ----
export type Status = {
  running: boolean;
  paused: boolean;
  gmail_connected: boolean;
  searches_today: number;
  search_cap: number;
  pending_drafts: number;
  last_run: Run | null;
};
export type Run = { id: string; started: string; finished: string | null; status: string };
export type Event = { id: number; run_id: string | null; task: string; level: 'info' | 'warn' | 'error'; message: string; ts: string };
export type Kind = 'industry' | 'advisor' | 'client' | 'professor'; // professor: past contacts only
export type Person = {
  id: string; kind: Kind; name: string; role: string; org: string; location: string | null;
  channel: 'email' | 'linkedin_note'; email: string | null; email_source_url: string | null;
  profile_url: string | null; linkedin_url: string | null; fit_score: number | null;
  why: string | null; hook: string | null; hook_url: string | null; extra: string | null; status: string;
};
export type Outreach = {
  id: number; person_id: string; type: 'initial' | 'follow_up' | 'reply'; subject: string; body: string;
  cv_path: string | null; status: string; sent_at: string | null; created_at: string;
};
export type Draft = Outreach &
  Pick<Person, 'name' | 'org' | 'role' | 'kind' | 'channel' | 'email' | 'email_source_url' | 'linkedin_url' | 'why' | 'hook' | 'hook_url' | 'fit_score' | 'extra'> & {
    attachments?: string[];
  };
export type ContactDetail = Person & { evidence: { claim: string; source_url: string }[]; outreach: Outreach[] };
export type Settings = {
  paused: boolean; industry_max: number; advisor_max: number; client_max: number;
  fit_min: number; search_monthly_quota: number; max_runtime_min: number; follow_up_days: number;
};
