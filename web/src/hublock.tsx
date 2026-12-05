/**
 * Fields StudioHub holds (StudioHub design §3.5, §5.2): shown, but locked, with StudioHub's mark
 * and a link to change them there. Standalone nothing is ever locked, so this shows its fields
 * as they are.
 */

import type { ComponentChildren } from 'preact';

export function HubLock({ at, children }: { at: string | null | undefined; children: ComponentChildren }) {
  if (!at) return <>{children}</>;
  return (
    <fieldset class="locked locked--hub" disabled>
      {children}
      <p class="locked__why">
        <span class="locked__hub" aria-hidden="true">◆</span> Set in StudioHub.{' '}
        {/* The hub's own page, outside Campaign's base path: a full page load. */}
        <a href={at} target="_top">Change in StudioHub</a>
      </p>
    </fieldset>
  );
}
