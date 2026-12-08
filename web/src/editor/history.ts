/** Undo and redo for the email being edited. Typing is undone a burst at a time, not a letter. */

import { useCallback, useRef, useState } from 'preact/hooks';
import type { CampaignDocument } from '../api';

const BURST_MS = 900;
const KEEP = 100;
type Change = CampaignDocument | ((doc: CampaignDocument) => CampaignDocument);

/** Same blocks in the same order: only their words or looks differ. */
const sameShape = (a: CampaignDocument, b: CampaignDocument): boolean =>
  a.sections.length === b.sections.length && a.sections.every((s, i) => s.id === b.sections[i]!.id);

export function useHistory(initial: CampaignDocument) {
  const [state, setState] = useState<{ past: CampaignDocument[]; now: CampaignDocument; next: CampaignDocument[] }>(
    { past: [], now: initial, next: [] });
  const last = useRef(0);

  const change = useCallback((to: Change) => {
    const at = Date.now();
    const burst = at - last.current < BURST_MS;
    last.current = at;
    setState((s) => {
      const doc = typeof to === 'function' ? to(s.now) : to;
      if (doc === s.now) return s;
      const past = burst && s.past.length && sameShape(doc, s.now) ? s.past : [...s.past, s.now].slice(-KEEP);
      return { past, now: doc, next: [] };
    });
  }, []);
  const undo = useCallback(() => {
    last.current = 0;
    setState((s) => (s.past.length ? { past: s.past.slice(0, -1), now: s.past.at(-1)!, next: [s.now, ...s.next] } : s));
  }, []);
  const redo = useCallback(() => {
    last.current = 0;
    setState((s) => (s.next.length ? { past: [...s.past, s.now], now: s.next[0]!, next: s.next.slice(1) } : s));
  }, []);
  return { document: state.now, change, undo, redo, canUndo: state.past.length > 0, canRedo: state.next.length > 0 };
}
