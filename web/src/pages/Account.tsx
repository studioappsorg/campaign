import { useState } from 'preact/hooks';
import { api } from '../api';
import { useSession } from '../session';
import { createPasskey, passkeysSupported } from '@studioapps/ui';
import { Button, describe, Field, Loading, Notice, PageHeader, useLoad, useSubmit } from '../ui';

export function Account() {
  const { session } = useSession();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [done, setDone] = useState(false);
  const { busy, error, onSubmit } = useSubmit(async () => {
    setDone(false);
    await api('/auth/password', 'POST', { current_password: current, new_password: next });
    setCurrent('');
    setNext('');
    setDone(true);
  });

  return (
    <>
      <PageHeader title="Your login" intro={`Logged in as ${session.user.email}.`} />
      <form class="card form-card" onSubmit={onSubmit}>
        <h2>Change password</h2>
        {error && <Notice tone="error">{error}</Notice>}
        {done && <Notice tone="success">Password changed. You've been logged out on your other devices.</Notice>}
        <Field
          label="Current password"
          type="password"
          value={current}
          onValue={setCurrent}
          autoComplete="current-password"
          required
        />
        <Field
          label="New password"
          type="password"
          value={next}
          onValue={setNext}
          autoComplete="new-password"
          hint="At least 10 characters."
          required
        />
        <div class="actions">
          <Button type="submit" variant="primary" busy={busy}>Change password</Button>
        </div>
      </form>
      <TwoStep />
    </>
  );
}

interface TwoStepStatus {
  authenticator: { id: string; added_at: string } | null;
  passkeys: Array<{ id: string; name: string; added_at: string }>;
  recovery_codes_left: number;
  recovery_codes?: string[] | null;
}

/** Optional two-step login and passkeys (StudioHub F9). Behind StudioHub, the hub's own apply. */
function TwoStep() {
  const [status, reload] = useLoad(() => api<TwoStepStatus>('/auth/two-step'));
  const [offer, setOffer] = useState<{ token: string; secret: string; grouped: string; qr_svg: string } | null>(null);
  const [code, setCode] = useState('');
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = (work: () => Promise<unknown>) => {
    setError(null);
    work()
      .then((r) => {
        const got = (r as TwoStepStatus | null)?.recovery_codes;
        if (got?.length) setCodes(got);
        reload();
      })
      .catch((e: unknown) => setError(e instanceof DOMException ? 'The passkey was cancelled.' : describe(e)));
  };
  return (
    <section class="card form-card">
      <h2>Two-step login and passkeys</h2>
      {error && <Notice tone="error">{error}</Notice>}
      {codes && (
        <Notice tone="success">
          Save these recovery codes somewhere safe. Each gets you in once if you lose your phone or passkey. They won't be shown again:
          <ol class="recovery-codes">{codes.map((c) => <li key={c}><code>{c}</code></li>)}</ol>
          <Button onClick={() => setCodes(null)}>I've saved them</Button>
        </Notice>
      )}
      <Loading result={status}>
        {() => status.state === 'ready' && (
          <>
            {status.data.authenticator ? (
              <p>Authenticator app: on. <Button onClick={() => run(() => api(`/auth/two-step/factors/${status.data.authenticator!.id}`, 'DELETE'))}>Remove</Button></p>
            ) : offer ? (
              <form onSubmit={(e) => { e.preventDefault(); run(() => api('/auth/two-step/authenticator/confirm', 'POST', { token: offer.token, code }).then((r) => { setOffer(null); setCode(''); return r; })); }}>
                <p class="muted small">Scan this with your authenticator app, or type in <code>{offer.grouped}</code>:</p>
                <div class="qr" dangerouslySetInnerHTML={{ __html: offer.qr_svg }} />
                <Field label="The 6-digit code it shows" value={code} onValue={setCode} autoComplete="one-time-code" required />
                <div class="actions"><Button type="submit" variant="primary">Turn it on</Button></div>
              </form>
            ) : (
              <Button onClick={() => run(() => api<typeof offer>('/auth/two-step/authenticator', 'POST').then(setOffer))}>Add an authenticator app</Button>
            )}
            {status.data.passkeys.map((p) => (
              <p key={p.id}>Passkey: {p.name}. <Button onClick={() => run(() => api(`/auth/two-step/factors/${p.id}`, 'DELETE'))}>Remove</Button></p>
            ))}
            {passkeysSupported() && (
              <Button onClick={() => run(async () => {
                const asked = await api<{ options: Record<string, unknown>; token: string }>('/auth/two-step/passkeys/options', 'POST');
                const answer = await createPasskey(asked.options);
                return api('/auth/two-step/passkeys', 'POST', { token: asked.token, answer });
              })}>Add a passkey on this device</Button>
            )}
            {(status.data.authenticator || status.data.passkeys.length > 0) && (
              <p class="muted small">
                {status.data.recovery_codes_left} recovery codes left.{' '}
                <Button onClick={() => run(() => api('/auth/two-step/recovery-codes', 'POST'))}>Make new ones</Button>
              </p>
            )}
          </>
        )}
      </Loading>
    </section>
  );
}
