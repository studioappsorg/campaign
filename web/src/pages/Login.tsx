import { useState } from 'preact/hooks';
import { api, type AuthStatus, type Session } from '../api';
import { Brand } from '../nav';
import { Link } from '../router';
import { passkeysSupported, usePasskey } from '@studioapps/ui';
import { Button, describe, Field, Notice, useSubmit } from '../ui';

type Answer = Session | { two_step: { token: string; methods: string[] } };

export function Login({ onDone, status }: { onDone: (session: Session) => void; status: AuthStatus }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [step, setStep] = useState<{ token: string; methods: string[] } | null>(null);
  const [code, setCode] = useState('');
  const [keyError, setKeyError] = useState<string | null>(null);
  const [keyBusy, setKeyBusy] = useState(false);
  const { busy, error, onSubmit } = useSubmit(async () => {
    if (step) {
      onDone(await api<Session>('/auth/login/code', 'POST', { token: step.token, code }));
      return;
    }
    const answer = await api<Answer>('/auth/login', 'POST', { email, password });
    if ('two_step' in answer) setStep(answer.two_step);
    else onDone(answer);
  });
  const passkey = async (token?: string) => {
    setKeyBusy(true);
    setKeyError(null);
    try {
      const asked = await api<{ options: Record<string, unknown>; token: string }>('/auth/login/passkey/options', 'POST', token ? { token } : {});
      const answer = await usePasskey(asked.options);
      onDone(await api<Session>('/auth/login/passkey', 'POST', { token: asked.token, answer }));
    } catch (e: unknown) {
      setKeyError(e instanceof DOMException ? 'The passkey was cancelled or not found.' : describe(e));
    } finally {
      setKeyBusy(false);
    }
  };

  if (step)
    return (
      <main class="auth">
        <form class="card auth__card" onSubmit={onSubmit}>
          <Brand />
          <h1>One more step</h1>
          {(error || keyError) && <Notice tone="error">{error ?? keyError}</Notice>}
          {step.methods.includes('passkey') && (
            <Button variant="primary" busy={keyBusy} onClick={() => void passkey(step.token)}>Use your passkey</Button>
          )}
          <Field
            label={step.methods.includes('authenticator') ? 'Code from your authenticator app, or a recovery code' : 'Recovery code'}
            value={code}
            onValue={setCode}
            autoComplete="one-time-code"
            required
          />
          <Button type="submit" busy={busy}>Continue</Button>
        </form>
      </main>
    );

  return (
    <main class="auth">
      <form class="card auth__card" onSubmit={onSubmit}>
        <Brand />
        <h1>Log in</h1>
        {(error || keyError) && <Notice tone="error">{error ?? keyError}</Notice>}
        <Field label="Email" type="email" value={email} onValue={setEmail} autoComplete="username webauthn" required />
        <Field
          label="Password"
          type="password"
          value={password}
          onValue={setPassword}
          autoComplete="current-password"
          required
        />
        <Button type="submit" variant="primary" busy={busy}>
          Log in
        </Button>
        {passkeysSupported() && <Button busy={keyBusy} onClick={() => void passkey()}>Log in with a passkey</Button>}
        {status.email ? (
          <p class="muted small"><Link href="/forgot">Forgotten your password?</Link></p>
        ) : (
          <p class="muted small">
            Locked out? Someone with access to the server can run <code>campaign reset-password --email you@…</code>
          </p>
        )}
        {status.signup === 'open' && (
          <p class="muted small">New here? <Link href="/register">Create an account</Link></p>
        )}
      </form>
    </main>
  );
}
