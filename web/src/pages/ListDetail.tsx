/** One list: who's on it, and its name. */

import { ServerPages, Tabs, type Tab } from '@studioapps/ui';
import { useState } from 'preact/hooks';
import { api, type MailingList, type Member, type MemberStatus } from '../api';
import { oneOf, usePref } from '../prefs';
import { Link, navigate, usePath } from '../router';
import { SignupFormCard } from './SignupFormCard';
import {
  Button, count, describe, EmptyState, Field, formatDate, fullName, Loading, Notice, PageHeader, useLoad, useSubmit,
} from '../ui';

const STATUSES: Array<[MemberStatus, string]> = [
  ['subscribed', 'Subscribed'],
  ['pending', 'Waiting for confirmation'],
  ['unsubscribed', 'Unsubscribed'],
];

export function ListDetail({ id }: { id: string }) {
  const [list, reload] = useLoad(() => api<MailingList>(`/lists/${id}`), [id]);
  return (
    <>
      <p class="crumbs"><Link href="/lists">← Lists</Link></p>
      <Loading result={list}>{() => list.state === 'ready' && <Detail list={list.data} reload={reload} />}</Loading>
    </>
  );
}

function Detail({ list, reload }: { list: MailingList; reload: () => void }) {
  const path = usePath();
  const here = `/lists/${list.id}`;
  const tabs: Tab[] = [
    [here, 'People', () => <People list={list} reload={reload} />],
    [`${here}/signup`, 'Signup form', () => <SignupFormCard key={list.updated_at} list={list} onSaved={reload} />],
    [`${here}/settings`, 'Name and delete', () => <ListSettings key={list.updated_at} list={list} reload={reload} />],
  ];
  return (
    <>
      <PageHeader
        title={list.name}
        intro={list.description || `${count(list.counts.subscribed, 'person', 'people')} subscribed`}
        actions={<Link href="/contacts/import" class="btn btn--plain">Import contacts</Link>}
      />
      <Tabs label={list.name} tabs={tabs} address={path} />
    </>
  );
}

function People({ list, reload }: { list: MailingList; reload: () => void }) {
  const [status, setStatus] = usePref<MemberStatus>('list-tab', 'subscribed', oneOf('subscribed', 'pending', 'unsubscribed'));
  const [error, setError] = useState<string | null>(null);
  const [again, setAgain] = useState(0);

  const unsubscribe = (m: Member) => {
    if (!confirm(`Unsubscribe ${m.email} from “${list.name}”?`)) return;
    setError(null);
    api(`/lists/${list.id}/members/${m.id}/unsubscribe`, 'POST')
      .then(() => { setAgain((n) => n + 1); reload(); })
      .catch((e: unknown) => setError(describe(e)));
  };

  return (
    <>
      {error && <Notice tone="error">{error}</Notice>}
      <div class="toolbar">
        <select aria-label="Who to show" value={status} onChange={(e) => setStatus(e.currentTarget.value as MemberStatus)}>
          {STATUSES.map(([s, label]) => <option key={s} value={s}>{label} ({list.counts[s].toLocaleString()})</option>)}
        </select>
        {status === 'pending' && <p class="hint">They signed up but haven't clicked the link we emailed yet. Links last 14 days.</p>}
      </div>
      <ServerPages<Member>
        of={status} row={52} again={again} problem={describe}
        load={(limit, offset) => api(`/lists/${list.id}/members?status=${status}&limit=${limit}&offset=${offset}`)}
        empty={(
          <EmptyState title={status === 'subscribed' ? 'Nobody on this list yet' : 'Nobody here'}>
            {status === 'subscribed' && <p>Import a spreadsheet, or add people from their contact page.</p>}
          </EmptyState>
        )}
      >
        {(shown) => (
          <table class="table">
            <thead>
              <tr>
                <th>Email</th><th>Name</th><th>{status === 'unsubscribed' ? 'Unsubscribed' : 'Joined'}</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {shown.map((m) => (
                <tr key={m.id}>
                  <td><Link href={`/contacts/${m.id}`} class="row-link">{m.email}</Link></td>
                  <td>{fullName(m) || '—'}</td>
                  <td>{formatDate(status === 'unsubscribed' ? m.unsubscribed_at : m.subscribed_at)}</td>
                  <td class="table__actions">
                    {status !== 'unsubscribed' && <span class="row-actions"><Button onClick={() => unsubscribe(m)}>Unsubscribe</Button></span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ServerPages>
    </>
  );
}

function ListSettings({ list, reload }: { list: MailingList; reload: () => void }) {
  const [error, setError] = useState<string | null>(null);
  const remove = () => {
    if (!confirm(`Delete the list “${list.name}”? The contacts stay; they're just no longer grouped in this list. Campaigns already sent aren't affected.`)) return;
    setError(null);
    api(`/lists/${list.id}`, 'DELETE').then(() => navigate('/lists')).catch((e: unknown) => setError(describe(e)));
  };
  return (
    <>
      <EditList list={list} onDone={reload} />
      {error && <Notice tone="error">{error}</Notice>}
      <section class="danger-zone">
        <div>
          <strong>Delete this list</strong>
          <p class="muted small">Contacts aren't deleted.</p>
        </div>
        <Button variant="danger" onClick={remove}>Delete list…</Button>
      </section>
    </>
  );
}

function EditList({ list, onDone }: { list: MailingList; onDone: () => void }) {
  const [name, setName] = useState(list.name);
  const [description, setDescription] = useState(list.description);
  const { busy, error, onSubmit } = useSubmit(async () => {
    await api(`/lists/${list.id}`, 'PATCH', { name, description });
    onDone();
  });
  return (
    <form class="card form-card" onSubmit={onSubmit}>
      {error && <Notice tone="error">{error}</Notice>}
      <Field label="Name" value={name} onValue={setName} required />
      <Field label="Description" value={description} onValue={setDescription} />
      <div class="actions">
        <Button type="submit" variant="primary" busy={busy}>Save</Button>
      </div>
    </form>
  );
}
