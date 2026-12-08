/** Right panel: the block that's selected, the email's look, or its subject. Each is split into
 * short tabs, so nothing has to be scrolled to. */

import type { ComponentChildren } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { api, type Brand, type CampaignDocument, type Palette, type SectionLibrary } from '../api';
import { useIsOwner } from '../session';
import { Button, Checkbox, describe, Notice } from '../ui';
import { ImageField, SettingField } from './fields';
import { groupsFor, isHalf } from './groups';
import { applyPreset, FONT_OPTIONS, LAYOUT_LIMITS, PALETTE_LABELS, presetMatches, restoreFeatured, updateBrand, updatePalette, type LayoutKey } from './model';

/** A row of small tabs, for parts of a panel. */
export function PartTabs<T extends string>({ label, parts, at, onPart }: { label: string; parts: Array<[T, ComponentChildren]>; at: T; onPart: (part: T) => void }) {
  return (
    <div class="part-tabs" role="group" aria-label={label}>
      {parts.map(([key, name]) => (
        <button key={key} type="button" class={key === at ? 'is-active' : ''} aria-pressed={key === at} onClick={() => onPart(key)}>{name}</button>
      ))}
    </div>
  );
}

/** A panel's contents, with a line at the bottom that explains whatever is pointed at or being
 * filled in, so the help is there without taking up room everywhere. */
export function Helped({ usual, children }: { usual: string; children: ComponentChildren }) {
  const [help, setHelp] = useState<string | null>(null);
  const find = (e: Event) => setHelp((e.target as Element).closest<HTMLElement>('[data-help]')?.dataset.help ?? null);
  return (
    <div class="helped" onFocusIn={find} onMouseOver={find} onMouseLeave={() => setHelp(null)}>
      <div class="helped__main">{children}</div>
      <p class="helped__help"><span aria-hidden="true">💡</span> {help ?? usual}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// A block

/** Go to a field: the words or picture just clicked in the email. */
export interface GoTo { key: string; turn: number }

export function BlockPanel({ document, library, sectionId, readOnly, goTo, onSetting }: {
  document: CampaignDocument;
  library: SectionLibrary;
  sectionId: string | null;
  readOnly: boolean;
  goTo: GoTo | null;
  onSetting: (key: string, value: string) => void;
}) {
  const section = document.sections.find((s) => s.id === sectionId);
  const definition = section && library.sections[section.type];
  const groups = section && definition ? groupsFor(section, definition) : [];
  const [chosen, setChosen] = useState('');
  const box = useRef<HTMLDivElement>(null);
  const group = groups.find((g) => g.label === chosen) ?? groups[0];

  useEffect(() => setChosen(''), [sectionId]);
  useEffect(() => {
    if (!goTo) return;
    const holds = groups.find((g) => g.fields.some((f) => f.key === goTo.key));
    if (holds) setChosen(holds.label);
    // Once its tab is showing.
    const timer = setTimeout(() => {
      const field = box.current?.querySelector<HTMLElement>(`[id="setting-${goTo.key}"]`);
      field?.focus();
      if (field instanceof HTMLTextAreaElement || (field instanceof HTMLInputElement && field.type === 'text')) {
        field.setSelectionRange(field.value.length, field.value.length);
      }
    }, 60);
    return () => clearTimeout(timer);
  }, [goTo]);

  if (!section) return <p class="muted panel-blank">Click any part of your email to change it.</p>;
  if (!definition) return <Notice tone="error">This block ({section.type}) isn't available.</Notice>;

  const usual = ['footer', 'unsubscribe'].includes(section.type)
    ? 'Every email gets an unsubscribe link and your address, even without this block.'
    : 'Changes show in the email as you type, and save themselves.';
  return (
    <Helped usual={usual}>
      <div ref={box} class="fields-box">
        <h2 class="inspector__title">{definition.label}</h2>
        {groups.length > 1 && <PartTabs label="Parts of this block" parts={groups.map((g) => [g.label, g.label])} at={group!.label} onPart={setChosen} />}
        <div class="fields">
          {group?.fields.map((field) => (
            <div key={`${section.id}-${field.key}`} class={isHalf(section.type, field.key) ? 'fields__half' : 'fields__full'}
                 data-help={field.key === 'featured' ? tintHelp(document) : field.hint}>
              <SettingField
                field={{ ...field, label: field.label.replace(/^Card \d: /, '').replace(/^./, (c) => c.toUpperCase()).replace(/ link$/, section.type === 'social' ? '' : ' link') }}
                value={section.settings[field.key] ?? definition.defaults[field.key] ?? ''}
                onValue={(value) => onSetting(field.key, value)}
                disabled={readOnly}
              />
            </div>
          ))}
          {!groups.length && <p class="muted">There's nothing to change in this block.</p>}
        </div>
      </div>
    </Helped>
  );
}

const tintHelp = (document: CampaignDocument): string => (document.brand.flatFeatured
  ? 'Tinted backgrounds are turned off under Look, then Colours.'
  : 'Puts a soft colour behind this block. Choose the colour under Look.');

// ---------------------------------------------------------------------------
// Subject

export interface Details {
  name: string;
  subject: string;
  preheader: string;
}

export function SubjectPanel({ details, from, readOnly, onChange, onSaveTemplate }: {
  details: Details;
  from: string;
  readOnly: boolean;
  onChange: (change: Partial<Details>) => void;
  onSaveTemplate: () => void;
}) {
  return (
    <Helped usual="This is all people see before they decide to open your email.">
      <h2 class="inspector__title">In their inbox</h2>
      <div class="inbox-look" aria-hidden="true">
        <span class="inbox-look__face">{(from || 'Y').slice(0, 1).toUpperCase()}</span>
        <span class="inbox-look__words">
          <strong>{from || 'Your business'}</strong>
          <b>{details.subject || 'Your subject line'}</b>
          <span>{details.preheader || 'The first line people see'}</span>
        </span>
      </div>
      <div class="fields">
        <div class="fields__full" data-help="What's in it for them? Short works best: about six words.">
          <SettingField field={{ key: 'subject', label: 'Subject line', kind: 'text' }} value={details.subject}
                        onValue={(subject) => onChange({ subject })} disabled={readOnly} />
        </div>
        <label class="field fields__full" for="setting-preheader" data-help="Shown after the subject in most inboxes. One short sentence that makes people want to open it.">
          <span>Line after the subject</span>
          <input id="setting-preheader" value={details.preheader} disabled={readOnly} maxLength={300}
                 onInput={(e) => onChange({ preheader: e.currentTarget.value })} />
        </label>
        <label class="field fields__full" for="setting-name" data-help="So you can find it again. Only you see this.">
          <span>Your name for it</span>
          <input id="setting-name" value={details.name} disabled={readOnly} maxLength={200}
                 onInput={(e) => onChange({ name: e.currentTarget.value })} />
        </label>
        <div class="fields__full" data-help="Saves this email's design to your computer. Open it from New campaign to use it again.">
          <Button onClick={onSaveTemplate}>Save as a template</Button>
        </div>
      </div>
    </Helped>
  );
}

// ---------------------------------------------------------------------------
// Look

type LookPart = 'style' | 'colours' | 'fonts' | 'logo' | 'size';
const LOOK_PARTS: Array<[LookPart, string]> = [['style', 'Style'], ['colours', 'Colours'], ['fonts', 'Fonts'], ['logo', 'Logo'], ['size', 'Size']];

export function LookPanel({ document, library, scheme, readOnly, onChange, onScheme }: {
  document: CampaignDocument;
  library: SectionLibrary;
  scheme: 'light' | 'dark';
  readOnly: boolean;
  onChange: (document: CampaignDocument) => void;
  onScheme: (scheme: 'light' | 'dark') => void;
}) {
  const owner = useIsOwner();
  const brand = document.brand;
  const [part, setPart] = useState<LookPart>('style');
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (change: Partial<Brand>) => onChange(updateBrand(document, change));
  useEffect(() => setSaved(false), [brand]);

  const saveForAll = async () => {
    setError(null);
    try {
      await api('/settings', 'PATCH', { brand });
      setSaved(true);
    } catch (e) {
      setError(describe(e));
    }
  };

  return (
    <Helped usual="This changes the whole email at once.">
      <h2 class="inspector__title">How it looks</h2>
      <PartTabs label="Parts of the look" parts={LOOK_PARTS} at={part} onPart={setPart} />
      <fieldset class="form look" disabled={readOnly}>
        {part === 'style' && (
          <div class="presets" data-help="Pick one to change the fonts, spacing and corners together. Your colours and logo stay.">
            {Object.entries(library.presets).map(([key, preset]) => {
              const current = presetMatches(brand, preset);
              return (
                <button key={key} type="button" class={`preset${current ? ' is-active' : ''}`} aria-pressed={current}
                        onClick={() => onChange(applyPreset(document, preset))}>
                  <strong>{preset.label}{current && <span class="preset__current"> · in use</span>}</strong>
                  <small>{preset.description}</small>
                </button>
              );
            })}
          </div>
        )}

        {part === 'colours' && (
          <>
            <div class="segmented" role="group" aria-label="Which colours"
                 data-help="Dark colours are for people whose mail app is in dark mode, like Apple Mail and Outlook. Gmail uses its own.">
              {(['light', 'dark'] as const).map((s) => (
                <button key={s} type="button" class={scheme === s ? 'is-active' : ''} aria-pressed={scheme === s} onClick={() => onScheme(s)}>
                  {s === 'light' ? '☀ Light' : '☾ Dark'}
                </button>
              ))}
            </div>
            <div class="colours">
              {(Object.keys(PALETTE_LABELS) as Array<keyof Palette>).filter((key) => key !== 'featured' || !brand.flatFeatured).map((key) => (
                <label key={key} class="colour" data-help="Click the colour to choose another.">
                  <input type="color" value={brand[scheme][key]}
                         onInput={(e) => onChange(updatePalette(document, scheme, key, e.currentTarget.value))} />
                  <span>{PALETTE_LABELS[key]}</span>
                </label>
              ))}
            </div>
            <div data-help="Blocks with Tinted background ticked get their own colour. Untick this and every block is plain.">
              <Checkbox label="Allow tinted backgrounds" checked={!brand.flatFeatured}
                        onChecked={(on) => onChange({ ...document, brand: on ? restoreFeatured({ ...brand, flatFeatured: false }) : { ...brand, flatFeatured: true } })} />
            </div>
          </>
        )}

        {part === 'fonts' && (
          <>
            {(['heading', 'body', 'small'] as const).map((key) => (
              <label key={key} class="field" data-help="These fonts work in every mail app.">
                <span>{{ heading: 'Headings', body: 'Main words', small: 'Small print' }[key]}</span>
                <select value={brand.fonts[key]} onChange={(e) => set({ fonts: { ...brand.fonts, [key]: e.currentTarget.value } })}>
                  {FONT_OPTIONS.map(([stack, label]) => <option key={stack} value={stack}>{label}</option>)}
                </select>
              </label>
            ))}
            <div class="toggles">
              <span>Words on buttons</span>
              <button type="button" class={`toggle${brand.button.bold ? ' is-active' : ''}`} aria-pressed={brand.button.bold} aria-label="Bold"
                      onClick={() => set({ button: { ...brand.button, bold: !brand.button.bold } })}><b>B</b></button>
              <button type="button" class={`toggle${brand.button.italic ? ' is-active' : ''}`} aria-pressed={brand.button.italic} aria-label="Italic"
                      onClick={() => set({ button: { ...brand.button, italic: !brand.button.italic } })}><i>I</i></button>
            </div>
          </>
        )}

        {part === 'logo' && (
          <div data-help="Goes at the top of your email, in the Header block. A solid background works best.">
            <ImageField id="brand-logo" label="Your logo" value={brand.logo} onValue={(logo) => set({ logo })} disabled={readOnly} />
          </div>
        )}

        {part === 'size' && (
          <>
            <div class="form-grid">
              {(Object.keys(LAYOUT_LIMITS) as LayoutKey[]).map((key) => {
                const limit = LAYOUT_LIMITS[key];
                return (
                  <label key={key} class="field" data-help={`From ${limit.min} to ${limit.max}. The usual size suits most emails.`}>
                    <span>{limit.label}</span>
                    <input type="number" min={limit.min} max={limit.max} value={brand[key]}
                           onChange={(e) => {
                             const n = Math.round(Number(e.currentTarget.value));
                             if (Number.isFinite(n)) set({ [key]: Math.min(limit.max, Math.max(limit.min, n)) });
                           }} />
                  </label>
                );
              })}
            </div>
            <div data-help="A small link at the top, for anyone whose mail app shows the email badly.">
              <Checkbox label="“View in browser” link" checked={brand.webLink !== false} onChecked={(on) => set({ webLink: on })} />
            </div>
          </>
        )}
      </fieldset>
      {!readOnly && owner && (
        <div class="look__save" data-help="Every new email you start will have these colours, fonts and logo.">
          <Button disabled={saved} onClick={() => void saveForAll()}>{saved ? '✓ New emails will look like this' : 'Use for every new email'}</Button>
          {error && <Notice tone="error">{error}</Notice>}
        </div>
      )}
    </Helped>
  );
}
