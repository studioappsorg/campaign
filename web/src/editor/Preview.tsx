/**
 * The email preview: the server renders the campaign exactly as it would be sent,
 * and it's shown in an iframe. Clicking a section in the preview selects it.
 *
 * The iframe runs no scripts (sandboxed). It shares the app's origin so the editor
 * can listen for clicks and outline the selected section inside it.
 *
 * The iframe is as tall as the email and doesn't scroll itself: the canvas around it
 * scrolls, so the scrollbar sits at the canvas's edge, next to the right-hand panel,
 * and follows it when the panels are resized.
 */

import { toCss } from '@studioapps/ui';
import type { ComponentChildren } from 'preact';
import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import { api, type CampaignDocument, type RenderedEmail } from '../api';
import { describe } from '../ui';
import type { Clicked } from './groups';
import { cssId } from './model';

const RENDER_DELAY_MS = 250;

interface Props {
  document: CampaignDocument;
  subject: string;
  preheader: string;
  scheme: 'light' | 'dark';
  device: 'desktop' | 'mobile';
  selected: string | null;
  onSelect: (id: string, clicked: Clicked) => void;
  /** Buttons for the selected block, shown on it. */
  tools?: ComponentChildren;
}

const EDITOR_STYLES = `
  html, body { overflow: hidden !important; }
  [class*="ms-s-"] { cursor: pointer; }
  [class*="ms-s-"]:hover { outline: 2px dashed rgba(71, 104, 218, .45); outline-offset: -2px; }
`;

export function Preview({ document, subject, preheader, scheme, device, selected, onSelect, tools }: Props) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [height, setHeight] = useState<number | null>(null);
  /** Where the selected block is, within the preview. */
  const [spot, setSpot] = useState<{ top: number; bottom: number; right: number; middle: number } | null>(null);
  const resize = useRef<ResizeObserver | null>(null);
  const ids = useRef(new Map<string, string>());
  /** A block just added, until the email has it. */
  const toReveal = useRef<string | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  // Re-render shortly after the last change.
  useEffect(() => {
    let live = true;  // a slow answer to an earlier change doesn't cover a later one
    const timer = setTimeout(() => {
      api<RenderedEmail>('/render', 'POST', { document, subject, preheader, scheme })
        .then((rendered) => {
          if (!live) return;
          setError(null);
          setHtml(forScheme(rendered.html));
        })
        .catch((e: unknown) => { if (live) setError(describe(e)); });
    }, RENDER_DELAY_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [document, subject, preheader, scheme]);

  ids.current = new Map(document.sections.map((s) => [cssId(s.id), s.id]));

  // Wire up each freshly loaded preview.
  const onLoad = () => {
    const doc = frame.current?.contentDocument;
    if (!doc) return;
    const style = doc.createElement('style');
    style.id = 'editor-styles';
    doc.head.append(style);
    const marker = doc.createElement('style');
    marker.id = 'editor-selection';
    doc.head.append(marker);
    paintSelection(doc, selected);
    doc.getElementById('editor-styles')!.textContent = EDITOR_STYLES;

    // Keep the frame as tall as the email: it changes as images load and as the
    // panels are resized (which reflows the email).
    const measure = () => {
      const el = frame.current;
      const borders = el ? el.offsetHeight - el.clientHeight : 0; // the phone outline in mobile view
      setHeight(contentHeight(doc) + borders);
    };
    measure();
    resize.current?.disconnect();
    resize.current = new ResizeObserver(measure);
    resize.current.observe(doc.body);
    const added = toReveal.current;
    if (added) setTimeout(() => {  // once the frame is as tall as the email
      if (frame.current && reveal(frame.current, added)) toReveal.current = null;
    }, 60);
    for (const image of doc.images) image.addEventListener('load', measure);

    doc.addEventListener('click', (event) => {
      const target = event.target as Element | null;
      if (target?.closest('a')) event.preventDefault(); // links never navigate inside the editor
      const sectionEl = target?.closest('[class*="ms-s-"]');
      const token = sectionEl && [...sectionEl.classList].find((c) => c.startsWith('ms-s-'));
      const id = token && ids.current.get(token.slice(5));
      if (!id) return;
      const piece = target?.closest('a, p, li, h1, h2, h3, h4, td, div');
      onSelectRef.current(id, { words: piece?.textContent ?? '', picture: target?.tagName === 'IMG' });
    });
    // Undo and the like work while the email has the keyboard, too.
    doc.addEventListener('keydown', (event) => {
      if (!window.dispatchEvent(new KeyboardEvent('keydown', { ...keys(event), cancelable: true }))) event.preventDefault();
    });
  };

  useEffect(() => () => resize.current?.disconnect(), []);

  useEffect(() => {
    const doc = frame.current?.contentDocument;
    if (doc) paintSelection(doc, selected);
  }, [selected, html]);

  useLayoutEffect(() => {
    const place = () => setSpot(frame.current && selected ? spotOf(frame.current, selected) : null);
    place();
    const watch = new ResizeObserver(place);
    if (frame.current) watch.observe(frame.current);
    frame.current?.addEventListener('load', place);
    const el = frame.current;
    return () => {
      watch.disconnect();
      el?.removeEventListener('load', place);
    };
  }, [selected, html, height, device]);

  // Bring a newly selected section into view (choosing it in the outline, or adding one).
  useEffect(() => {
    toReveal.current = selected;
    if (selected && frame.current && reveal(frame.current, selected)) toReveal.current = null;
  }, [selected]);

  return (
    <div class={`preview preview--${device}`}>
      {error && <div class="notice notice--error preview__error">{error}</div>}
      {html === null && !error && <p class="muted preview__loading">Rendering…</p>}
      {html !== null && (
        <iframe
          ref={frame}
          title="Email preview"
          class="preview__frame"
          style={{ colorScheme: scheme, height: height === null ? undefined : `${height}px` }}
          scrolling="no"
          sandbox="allow-same-origin"
          srcdoc={html}
          onLoad={onLoad}
        />
      )}
      {tools && spot && <div class="block-tools" style={{ top: `${spot.top}px`, left: `${spot.right}px` }}>{tools}</div>}
    </div>
  );
}

/**
 * The light email carries its dark palette in an `@media (prefers-color-scheme: dark)`
 * block, so mail apps in dark mode can switch to it. In the editor that block would follow
 * the computer's (or Campaign's) dark mode and cover the light palette being edited, so
 * it's switched off: the preview always shows the version asked for (useEmailScheme).
 * (The dark preview is rendered with the dark palette directly and has no such block.)
 */
export function forScheme(html: string): string {
  return html
    .replace(/@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)/gi, '@media not all')
    .replace(/<head(\s[^>]*)?>/i, (head) => head + OWN_COLOURS);
}

/**
 * Browsers that darken pages by themselves (Chrome's auto dark mode and the like) would
 * also darken the email, so the preview stops being what readers see. "only light" turns
 * that off; the email's own colours, light or dark palette, do the rest.
 */
const OWN_COLOURS = '<meta name="color-scheme" content="only light">';

function paintSelection(doc: Document, selected: string | null): void {
  const marker = doc.getElementById('editor-selection');
  if (!marker) return;
  marker.textContent = selected
    ? `.ms-s-${CSS.escape(cssId(selected))} { outline: 3px solid #4768da !important; outline-offset: -3px; }`
    : '';
}

/** The email's height: the bottom of its content, which (unlike the page's scroll
 * height) shrinks again when the email gets shorter. */
function contentHeight(doc: Document): number {
  const bottoms = [...doc.body.children].map((el) => el.getBoundingClientRect().bottom);
  return Math.ceil(Math.max(0, ...bottoms));
}

/** Scroll the canvas just enough to show the selected section. */
function reveal(frame: HTMLIFrameElement, selected: string): boolean {
  const doc = frame.contentDocument;
  const el = doc?.querySelector(`.ms-s-${CSS.escape(cssId(selected))}`);
  const canvas = frame.closest('.editor__canvas');
  if (!el || !canvas) return false;
  // In the app's own pixels: the frame and canvas are measured on the screen, which differs
  // when the app is scaled to fit; what's inside the frame is in its own (the same as the app's).
  const rect = canvas.getBoundingClientRect();
  const view = { top: toCss(rect.top), bottom: toCss(rect.bottom) };
  const top = toCss(frame.getBoundingClientRect().top) + el.getBoundingClientRect().top;
  const bottom = top + el.getBoundingClientRect().height;
  const margin = 24;
  if (top < view.top + margin) {
    canvas.scrollBy({ top: top - view.top - margin, behavior: 'smooth' });
  } else if (bottom > view.bottom - margin) {
    // Show its bottom, unless it's taller than the view: then show its top.
    const by = Math.min(bottom - view.bottom + margin, top - view.top - margin);
    canvas.scrollBy({ top: by, behavior: 'smooth' });
  }
  return true;
}

const keys = (e: KeyboardEvent): KeyboardEventInit =>
  ({ key: e.key, code: e.code, ctrlKey: e.ctrlKey, metaKey: e.metaKey, shiftKey: e.shiftKey, altKey: e.altKey });

/** A block's place, measured from the preview's top left. */
function spotOf(frame: HTMLIFrameElement, selected: string): { top: number; bottom: number; right: number; middle: number } | null {
  const pieces = [...(frame.contentDocument?.querySelectorAll(`.ms-s-${CSS.escape(cssId(selected))}`) ?? [])].map((el) => el.getBoundingClientRect());
  if (!pieces.length) return null;
  const top = frame.offsetTop + frame.clientTop;
  const left = frame.offsetLeft + frame.clientLeft;
  const right = Math.max(...pieces.map((r) => r.right));
  return {
    top: top + Math.min(...pieces.map((r) => r.top)),
    bottom: top + Math.max(...pieces.map((r) => r.bottom)),
    right: left + right,
    middle: left + (Math.min(...pieces.map((r) => r.left)) + right) / 2,
  };
}
