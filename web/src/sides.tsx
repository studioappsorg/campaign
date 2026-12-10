/**
 * The panels beside every screen. Left: what to do next, and how it's going. Right: how to do
 * what this screen is for, in a few short steps.
 */

import type { ComponentChildren } from 'preact';
import type { PanelContent } from '@studioapps/ui';
import { useEffect, useState } from 'preact/hooks';
import { api } from './api';
import { Link } from './router';
import { formatDate } from './ui';

interface Overview {
  attention: Array<{ key: string; text: string; detail?: string; level: 'urgent' | 'normal' | 'info'; link: string }>;
  drafts: Array<{ id: string; name: string }>;
  scheduled: Array<{ id: string; name: string; scheduled_at: string }>;
  lists: number;
  subscribers: number;
  sent_month: number;
  campaigns_month: number;
}

// ---------------------------------------------------------------------------
// Left: what to do next

/** Read afresh on each screen, so it's right after something's been added or sent. */
export function useNextSteps(path: string): PanelContent {
  const [overview, setOverview] = useState<Overview | null>(null);
  useEffect(() => {
    let current = true;
    api<Overview>('/overview').then((o) => current && setOverview(o)).catch(() => undefined);
    return () => { current = false; };
  }, [path]);
  return {
    title: 'What to do next',
    count: overview?.attention.length,
    body: overview && <NextSteps overview={overview} />,
  };
}

function Next({ href, title, detail, urgent }: { href: string; title: string; detail?: string; urgent?: boolean }) {
  return (
    <li class={`next${urgent ? ' next--urgent' : ''}`}>
      <Link href={href} class="next__link">
        <strong>{title}</strong>
        {detail && <span>{detail}</span>}
      </Link>
    </li>
  );
}

function NextSteps({ overview: o }: { overview: Overview }) {
  const waiting = o.attention.length + o.drafts.length + o.scheduled.length;
  return (
    <>
      <ul class="next-list">
        {o.attention.map((i) => <Next key={i.key} href={i.link} title={i.text} detail={i.detail} urgent={i.level === 'urgent'} />)}
        {!o.lists && <Next href="/lists" title="Make your first list" detail="A list is who your emails go to." />}
        {o.lists > 0 && !o.subscribers && <Next href="/contacts/import" title="Add your people" detail="Bring them in from a spreadsheet." />}
        {o.drafts.map((d) => <Next key={d.id} href={`/campaigns/${d.id}`} title={`Finish “${d.name}”`} detail="Not sent yet" />)}
        {o.scheduled.map((s) => <Next key={s.id} href={`/campaigns/${s.id}/report`} title={`“${s.name}” is ready to go`} detail={`Goes out ${formatDate(s.scheduled_at)}`} />)}
        {!waiting && o.subscribers > 0 && <Next href="/campaigns" title="Write a new email" detail="Nothing's waiting. Ready when you are." />}
      </ul>
      <h3 class="side-title">How it's going</h3>
      <dl class="side-figures">
        <div><dt>People on your lists</dt><dd>{o.subscribers.toLocaleString()}</dd></div>
        <div><dt>Emails sent this month</dt><dd>{o.sent_month.toLocaleString()}</dd></div>
        <div><dt>Campaigns this month</dt><dd>{o.campaigns_month.toLocaleString()}</dd></div>
      </dl>
    </>
  );
}

// ---------------------------------------------------------------------------
// Right: how to

interface Help { steps?: ComponentChildren[]; good?: string[] }

/** Most specific first: the first whose start matches. */
const HELP: Array<[start: RegExp, help: Help]> = [
  [/^\/campaigns\/[^/]+\/send/, {
    steps: ['Tick who should get it.', 'Send yourself a test, and read it on your phone.', 'When everything has a tick, press Send.'],
    good: ['Nothing goes out until you press the last button.', 'Not ready? Just leave. It stays a draft.'],
  }],
  [/^\/campaigns\/[^/]+\/report/, {
    good: ['Delivered means it reached their mail service.', 'A bounce is an address that doesn’t work. It isn’t emailed again.', 'A few people leaving your list each time is normal.'],
  }],
  [/^\/campaigns/, {
    steps: ['Press New campaign and pick a design you like.', 'Click anything in the email to change it.', 'Press Next: send, and choose who gets it.'],
    good: ['Liked an old one? Press Copy to start from it.', 'Your work saves itself as you go.'],
  }],
  [/^\/contacts\/import/, {
    steps: ['In Excel or Google Sheets, save your list as CSV.', 'Choose the file here.', 'Check the columns look right, then import.'],
    good: ['Only add people who said yes. It keeps you out of spam folders.'],
  }],
  [/^\/contacts\/suppressed/, { good: ['These addresses bounced, complained or asked to stop. Campaign never emails them.'] }],
  [/^\/contacts/, {
    steps: ['To add one person, press Add a contact.', 'To add lots, press Import from a spreadsheet.', 'Click someone to change their details or lists.'],
    good: ['Only add people who said yes to hearing from you.', 'Anyone who unsubscribes is taken off for you.'],
  }],
  [/^\/lists/, {
    steps: ['Press New list and give it a name.', 'Open it, then add people or turn on a signup form.', 'Pick the list when you send.'],
    good: ['Most businesses need just one list.', 'A signup form on your website fills your list for you.'],
  }],
  [/^\/settings\/(sending|bounces|domain|test)/, {
    good: ['You only do this once.', 'If someone looks after your website, they can help with this page.'],
  }],
  [/^\/settings/, {
    good: ['Your business name and address go at the bottom of every email. The law asks for them.', 'For colours, fonts and your logo: open an email, choose Look, then “Use for every new email”.'],
  }],
  [/^\/help/, { good: ['Click a question to see its answer.'] }],
  [/^\/setup/, { good: ['Do these in order. Each one takes a few minutes.', 'You can stop and come back any time.'] }],
];

export function helpFor(path: string): PanelContent | undefined {
  const help = HELP.find(([start]) => start.test(path))?.[1];
  if (!help) return undefined;
  return {
    title: 'How to',
    body: (
      <div class="howto">
        {help.steps && <ol class="howto__steps">{help.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>}
        {help.good && (
          <>
            {help.steps && <h3 class="side-title">Good to know</h3>}
            <ul class="howto__good">{help.good.map((g) => <li key={g}>{g}</li>)}</ul>
          </>
        )}
        {path !== '/help' && <p class="howto__more"><Link href="/help">More answers</Link></p>}
      </div>
    ),
  };
}
