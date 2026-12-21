/** Sign-in with e-mail and password (the local account). SSO comes later. */
import { PasswordInput, TextInput } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { ApiError } from '../api';
import { useAuth } from '../auth';
import { LogoMark, Wordmark } from '../shell/Logo';

export function LoginPage() {
  const { signIn } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Der Server ist nicht erreichbar. Versuch es gleich nochmals.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <div className="login-card fade">
        <form onSubmit={submit} noValidate>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <LogoMark size={36} />
            <span className="wordmark" style={{ fontSize: 26 }}>
              <Wordmark />
            </span>
          </div>
          <div>
            <h1 style={{ margin: 0, fontSize: 20, fontWeight: 600, letterSpacing: '-0.01em' }}>Anmelden</h1>
            <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>Dossra findet, was dein Büro schon weiss.</div>
          </div>
          <TextInput label="E-Mail" type="email" autoComplete="username" required value={email}
            onChange={(e) => setEmail(e.currentTarget.value)} autoFocus />
          <PasswordInput label="Passwort" autoComplete="current-password" required value={password}
            onChange={(e) => setPassword(e.currentTarget.value)} />
          {error && (
            <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>
              {error}
            </div>
          )}
          <button type="submit" className="primary-button" disabled={busy || !email || !password}>
            {busy ? 'Anmelden …' : 'Anmelden'}
          </button>
        </form>
        <div className="login-foot">
          <span>Läuft im Büro</span>
          <span>Dossra · by BitsAndBricks</span>
        </div>
      </div>
    </div>
  );
}
