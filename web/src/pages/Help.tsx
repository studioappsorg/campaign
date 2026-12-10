/** Help: short answers to the common questions, one click from anywhere. */

import type { ComponentChildren } from 'preact';
import { Link } from '../router';
import { HUB } from '../studio';
import { PageHeader } from '../ui';

const QUESTIONS: Array<[string, ComponentChildren]> = [
  ['How do I get people onto my list?', <>Add them one at a time or import a spreadsheet in <Link href="/contacts">Contacts</Link>, or open a list in <Link href="/lists">Lists</Link> and turn on its signup form for your website. Only add people who said yes.</>],
  ['How do I check an email before it goes?', <>On the send step, send yourself a test and read it on your phone. Nothing goes out until you press the last button.</>],
  ['Can I send it later?', <>Yes. On the send step, choose a time instead of Now, then press Schedule. Until then you can still change it.</>],
  ['What happens when someone unsubscribes?', <>Every email has a link to leave. They’re taken off for you, and Campaign never emails them again. So are addresses that bounce or report spam: see <Link href="/contacts/suppressed">Addresses never emailed</Link> under Contacts.</>],
  ['How do I make every email look the same?', <>Open an email, choose Look, set your colours, fonts and logo, then press “Use for every new email”.</>],
  ['What do the numbers in a report mean?', <>Sent: handed to your sending service. Delivered: it reached their mail service. Bounced: an address that doesn’t work. A few people unsubscribing each time is normal.</>],
  ['Why are my emails going to spam?', HUB
    ? <>Check your domain’s records in StudioHub’s Business settings, under Sending. Only email people who asked to hear from you.</>
    : <>Finish the step “Prove your emails are really from you” in <Link href="/setup">Get set up</Link>. Only email people who asked to hear from you.</>],
  ['Where is my data?', HUB ? <>On your server. StudioHub backs it up with everything else.</> : <>In one file on your server, backed up daily by the installer. Two weeks of backups are kept.</>],
];

export function Help() {
  return (
    <>
      <PageHeader title="Help" intro="Quick answers. Click a question." />
      <div class="help">
        {QUESTIONS.map(([q, a]) => (
          <details class="card" key={q} name="help">
            <summary><strong>{q}</strong></summary>
            <p class="help-answer">{a}</p>
          </details>
        ))}
        <p class="muted small">Getting started again: <Link href="/setup">the first steps</Link>.</p>
      </div>
    </>
  );
}
