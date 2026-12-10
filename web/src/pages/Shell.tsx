/** The signed-in layout: the app bar across the top, the current screen below. */

import type { ComponentChildren, JSX } from 'preact';
import { useEffect, useRef } from 'preact/hooks';
import { RecordBox, recordPath, useScreen, type Opened } from '../recordbox';
import { match, navigate, usePath } from '../router';
import { CampaignEditor } from '../editor/CampaignEditor';
import { openDrawer, Workspace } from '@studioapps/ui';
import { AppBar } from '../nav';
import { helpFor, useNextSteps } from '../sides';
import { useSession } from '../session';
import { Account } from './Account';
import { AllAccounts, NoAccount } from './Accounts';
import { GettingStarted } from './GettingStarted';
import { Help } from './Help';
import { CampaignReport } from './CampaignReport';
import { ContactDetail } from './ContactDetail';
import { Import } from './Import';
import { ListDetail } from './ListDetail';
import { SendCampaign } from './SendCampaign';
import { Suppressions } from './Suppressions';
import { Campaigns } from './Campaigns';
import { Contacts } from './Contacts';
import { Lists } from './Lists';
import { NotFound } from './NotFound';
import { SettingsPage } from './Settings';
import { Users } from './Users';

type Params = Record<string, string>;

/** Exact patterns, most specific first. */
const ROUTES: Array<[string, (p: Params) => JSX.Element]> = [
  ['/campaigns', () => <Campaigns />],
  ['/campaigns/:id/send', (p) => <SendCampaign key={p.id} id={p.id!} />],
  ['/campaigns/:id/report', (p) => <CampaignReport key={p.id} id={p.id!} />],
  ['/contacts', () => <Contacts />],
  ['/contacts/import', () => <Import />],
  ['/contacts/suppressed', () => <Suppressions />],
  ['/lists', () => <Lists />],
  ['/settings', () => <SettingsPage />],
  ['/settings/:tab', () => <SettingsPage />],
  ['/users', () => <Users />],
  ['/account', () => <Account />],
  ['/accounts', () => <AllAccounts />],
  ['/setup', () => <GettingStarted />],
  ['/help', () => <Help />],
];

export function Shell() {
  const { session } = useSession();
  // Everything below starts afresh when another account is opened.
  return <AccountScreens key={session.account?.id ?? 'none'} />;
}

/** A contact or a list, in a box over its list. */
function opened(path: string): Opened | null {
  const contact = recordPath(path, '/contacts');
  if (contact && (!contact.rest || contact.rest === 'history')) return { key: `c/${contact.id}`, behind: '/contacts', show: () => <ContactDetail id={contact.id} /> };
  const list = recordPath(path, '/lists');
  if (list) return { key: `l/${list.id}`, behind: '/lists', show: () => <ListDetail id={list.id} /> };
  return null;
}

function AccountScreens() {
  const { session } = useSession();
  const rawPath = usePath();
  // A link in a side panel (More answers, say) closes it on the way.
  useEffect(() => openDrawer(null), [rawPath]);
  const record = opened(rawPath);
  const screen = useScreen(rawPath === '/' ? '/campaigns' : rawPath, record);

  // The home address shows campaigns; fix the address bar once listeners are in place.
  useEffect(() => {
    if (rawPath === '/') navigate('/campaigns', { replace: true });
  }, [rawPath]);
  const path = screen;

  // Without an account open, only your login and (for the administrator) the accounts list.
  if (!session.account && path !== '/account' && path !== '/accounts') {
    return (
      <div class="shell shell--app">
        <AppBar />
        <div class="workspace"><main class="content"><div class="content__page"><NoAccount /></div></main></div>
      </div>
    );
  }

  // The editor has its own layout below the same app bar.
  const editing = match('/campaigns/:id', path);
  if (editing) return <CampaignEditor key={editing.id} campaignId={editing.id!} />;

  let page: JSX.Element | null = null;
  for (const [pattern, render] of ROUTES) {
    const params = match(pattern, path);
    if (params) {
      page = render(params);
      break;
    }
  }

  return (
    <>
      <Screen path={path}>{page ?? <NotFound />}</Screen>
      {record && <RecordBox key={record.key} onClose={() => navigate(path)}>{record.show()}</RecordBox>}
    </>
  );
}

/** One screen, with what to do next on its left and how to do it on its right. */
function Screen({ path, children }: { path: string; children: ComponentChildren }) {
  const left = useNextSteps(path);
  const main = useRef<HTMLElement>(null);
  // On a computer this part scrolls, not the window, so a new screen starts at its top.
  useEffect(() => main.current?.scrollTo(0, 0), [path]);
  return (
    <div class="shell shell--app">
      <AppBar />
      <Workspace left={left} right={helpFor(path)}>
        <main class="content" ref={main}><div class="content__page">{children}</div></main>
      </Workspace>
    </div>
  );
}
