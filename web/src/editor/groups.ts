/**
 * A block's fields in short groups, a tab each, so the panel never has to scroll. Also: which
 * field holds the words (or picture) someone clicked in the email.
 */

import type { FieldDef, Section, SectionDef } from '../api';

export interface Group { label: string; fields: FieldDef[] }

/** Where the plain rule (words, then how it looks) isn't enough. */
const NAMED: Record<string, Array<[label: string, keys: string[]]>> = {
  header: [['Words', ['brand', 'tagline']], ['Logo', ['imageUrl', 'imageAlt', 'imageLink']]],
  heroImage: [['Words', ['title', 'text']], ['Picture', ['url']], ['Button', ['buttonText', 'buttonUrl']]],
  image: [['Picture', ['url', 'alt', 'link']]],
  imageText: [['Words', ['title', 'body']], ['Picture', ['url', 'alt', 'link']]],
  products: [1, 2, 3].map((n) => [`No. ${n}`, ['image', 'alt', 'name', 'price', 'text', 'link'].map((k) => `${k}${n}`)]),
  video: [['Video', ['url', 'caption', 'buttonText']], ['Picture', ['thumbnail']]],
  columns: [['Left', ['leftTitle', 'leftBody']], ['Right', ['rightTitle', 'rightBody']]],
  offer: [['Words', ['eyebrow', 'title', 'body']], ['Button', ['code', 'button', 'url']]],
  event: [['Event', ['title', 'date', 'time', 'place', 'placeLink']], ['Words', ['eyebrow', 'description']], ['Button', ['button', 'url']]],
  social: [['Links', ['website', 'facebook', 'instagram', 'linkedin', 'youtube', 'x']], ['More links', ['tiktok', 'pinterest', 'whatsapp', 'threads', 'bluesky', 'mastodon']]],
};
const LOOKS = new Set(['toggle', 'select', 'number', 'colour']);

/** Two of these share a row. */
export const isHalf = (type: string, key: string): boolean =>
  (type === 'social' && !['title', 'style', 'colour', 'customColour', 'size'].includes(key)) || /^(name|price|text|link)\d$/.test(key) || key === 'date' || key === 'time';

export function groupsFor(section: Section, definition: SectionDef): Group[] {
  const shown = definition.fields.filter((f) => !hidden(f, section.settings, definition.defaults));
  const named = NAMED[section.type] ?? [];
  const groups: Group[] = named.map(([label, keys]) => ({ label, fields: keys.flatMap((k) => shown.filter((f) => f.key === k)) }));
  const rest = shown.filter((f) => !named.some(([, keys]) => keys.includes(f.key)));
  const words = rest.filter((f) => !LOOKS.has(f.kind) && section.type !== 'social' && section.type !== 'products');
  if (words.length) groups.unshift({ label: 'Words', fields: words });
  const looks = rest.filter((f) => !words.includes(f));
  if (looks.length) groups.push({ label: 'Style', fields: looks });
  return groups.filter((g) => g.fields.length);
}

/** Fields that don't apply right now, per their `hideWhen` in sections.json. */
function hidden(field: FieldDef, settings: Record<string, string>, defaults: Record<string, string>): boolean {
  return Object.entries(field.hideWhen ?? {}).some(([key, values]) =>
    (Array.isArray(values) ? values : [values]).includes(settings[key] ?? defaults[key] ?? ''));
}

/** What was clicked in the email. */
export interface Clicked { words: string; picture: boolean }

/** Words as they read in the email: no formatting marks, spaces evened out. */
const plain = (text: string): string =>
  text.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/^\s*[-•]\s+/gm, '').replace(/[*_]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();

/** The field behind what was clicked, or null if it can't be told. */
export function fieldAt(section: Section, definition: SectionDef, clicked: Clicked): string | null {
  const fields = groupsFor(section, definition).flatMap((g) => g.fields);
  if (clicked.picture) return fields.find((f) => f.kind === 'image')?.key ?? null;
  const words = plain(clicked.words);
  if (!words) return null;
  let best: { key: string; score: number } | null = null;
  for (const field of fields) {
    if (field.kind !== 'text' && field.kind !== 'textarea') continue;
    const value = plain(section.settings[field.key] ?? definition.defaults[field.key] ?? '');
    if (!value) continue;
    const score = value === words ? Infinity : value.includes(words) ? words.length : words.includes(value) ? value.length : 0;
    if (score > (best?.score ?? 0)) best = { key: field.key, score };
  }
  return best?.key ?? null;
}
