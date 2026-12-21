/**
 * /admin/personen: people, their role and their NAS groups. The NAS groups decide which files someone finds; admins
 * see no more files than their groups allow.
 */
import { Modal, PasswordInput, Select, Switch, TagsInput, TextInput } from '@mantine/core';
import { useState, type FormEvent } from 'react';
import { formatAgo } from '../../format';
import { createUser, listGroups, listUsers, updateUser, type AdminUser } from './api';
import { AdminTabs, ErrorBox, Loading, useLoad } from './common';

export function UsersPage() {
  const users = useLoad(listUsers);
  const groups = useLoad(listGroups);
  const [editing, setEditing] = useState<AdminUser | 'new' | null>(null);

  return (
    <>
      <AdminTabs />
      <ErrorBox message={users.error} />
      <div className="admin-actions" style={{ justifyContent: 'space-between' }}>
        <div style={{ color: 'var(--d-muted)', fontSize: 14 }}>
          Die NAS-Gruppen bestimmen, welche Dateien jemand findet. Auch Admins sehen nur, was ihre Gruppen erlauben.
        </div>
        <button type="button" className="primary-button" onClick={() => setEditing('new')}>Person hinzufügen</button>
      </div>
      {!users.data && !users.error && <Loading />}
      {users.data && (
        <div className="planliste-wrap">
          <table className="planliste">
            <thead>
              <tr><th>Name</th><th>E-Mail</th><th>Rolle</th><th>NAS-Gruppen</th><th>Zuletzt angemeldet</th></tr>
            </thead>
            <tbody>
              {users.data.map((u) => (
                <tr key={u.id} onClick={() => setEditing(u)}>
                  <td className="doc-name">
                    {u.name}
                    {!u.active && <span className="ext">gesperrt</span>}
                  </td>
                  <td className="cell-mono">{u.email}</td>
                  <td>{u.role === 'admin' ? 'Admin' : 'Mitglied'}</td>
                  <td>{u.nas_groups.length ? u.nas_groups.map((g) => <span key={g} className="tag" style={{ marginRight: 4 }}>{g}</span>) : '–'}</td>
                  <td className="cell-mono">{u.last_login ? formatAgo(u.last_login) : 'noch nie'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Modal opened={editing !== null} onClose={() => setEditing(null)} centered size="lg"
        title={editing === 'new' ? 'Person hinzufügen' : 'Person bearbeiten'}>
        {editing !== null && (
          <UserForm user={editing === 'new' ? null : editing} groups={groups.data ?? []}
            onDone={() => {
              setEditing(null);
              users.reload();
              groups.reload();
            }} />
        )}
      </Modal>
    </>
  );
}

function UserForm({ user, groups, onDone }: { user: AdminUser | null; groups: string[]; onDone: () => void }) {
  const [email, setEmail] = useState(user?.email ?? '');
  const [name, setName] = useState(user?.name ?? '');
  const [role, setRole] = useState<'admin' | 'member'>(user?.role ?? 'member');
  const [nasGroups, setNasGroups] = useState<string[]>(user?.nas_groups ?? []);
  const [active, setActive] = useState(user?.active ?? true);
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (user) {
        await updateUser(user.id, { name, role, nas_groups: nasGroups, active, ...(password ? { password } : {}) });
      } else {
        await createUser({ email, name, role, nas_groups: nasGroups, ...(password ? { password } : {}) });
      }
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <TextInput label="E-Mail" type="email" required disabled={!!user} value={email} onChange={(e) => setEmail(e.currentTarget.value)} />
      <TextInput label="Name" required value={name} onChange={(e) => setName(e.currentTarget.value)} />
      <Select label="Rolle" value={role} onChange={(v) => setRole((v as 'admin' | 'member') ?? 'member')} allowDeselect={false}
        data={[{ value: 'member', label: 'Mitglied' }, { value: 'admin', label: 'Admin (darf System verwalten)' }]} />
      <TagsInput label="NAS-Gruppen" data={groups} value={nasGroups} onChange={setNasGroups}
        description="Wie auf dem NAS, z. B. projekte, leitung. Ohne Gruppe findet die Person keine Dateien." />
      <PasswordInput label={user ? 'Neues Passwort' : 'Passwort'} autoComplete="new-password" value={password}
        onChange={(e) => setPassword(e.currentTarget.value)}
        description={user ? 'Leer lassen, um es zu behalten. Mindestens 10 Zeichen.' : 'Mindestens 10 Zeichen.'} />
      {user && <Switch label="Aktiv (darf sich anmelden)" checked={active} onChange={(e) => setActive(e.currentTarget.checked)} />}
      {user && <div style={{ fontSize: 13, color: 'var(--d-muted)' }}>Ändern sich Rolle, Gruppen oder Status, muss sich die Person neu anmelden.</div>}
      {error && <div role="alert" style={{ color: 'var(--bnb-err, #b91c1c)', fontSize: 14 }}>{error}</div>}
      <div className="admin-actions">
        <button type="submit" className="primary-button" disabled={busy || !name.trim() || (!user && !email.trim())}>
          {busy ? 'Speichert …' : 'Speichern'}
        </button>
      </div>
    </form>
  );
}
