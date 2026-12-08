/** Inputs for section settings, driven by each field's kind in sections.json. */

import type { RefObject } from 'preact';
import { useLayoutEffect, useRef, useState } from 'preact/hooks';
import { upload, type Asset, type FieldDef } from '../api';
import { Checkbox, describe } from '../ui';

const MERGE_TAGS: Array<[tag: string, label: string]> = [
  ['{{first_name|there}}', 'First name (or "there")'],
  ['{{last_name}}', 'Last name'],
  ['{{email}}', 'Email address'],
];

/** One-line fields where a reader's name makes sense. */
const NAMED = new Set(['subject', 'title', 'heading', 'message']);

type TextInput = HTMLInputElement | HTMLTextAreaElement;

/** Insert text at the cursor of an input, as if typed. */
function insertAtCursor(input: TextInput, text: string, onValue: (value: string) => void): void {
  const start = input.selectionStart ?? input.value.length;
  const end = input.selectionEnd ?? start;
  const value = input.value.slice(0, start) + text + input.value.slice(end);
  onValue(value);
  requestAnimationFrame(() => {
    input.focus();
    input.setSelectionRange(start + text.length, start + text.length);
  });
}

function MergeTagMenu({ target, onValue }: { target: () => TextInput | null; onValue: (v: string) => void }) {
  return (
    <select
      class="merge-menu"
      aria-label="Insert a personal detail"
      value=""
      onChange={(e) => {
        const input = target();
        if (input && e.currentTarget.value) insertAtCursor(input, e.currentTarget.value, onValue);
        e.currentTarget.value = '';
      }}
    >
      <option value="">+ Their name</option>
      {MERGE_TAGS.map(([tag, label]) => (
        <option key={tag} value={tag}>{label}</option>
      ))}
    </select>
  );
}

interface FieldProps {
  field: FieldDef;
  value: string;
  onValue: (value: string) => void;
  disabled?: boolean;
  /** Extra help under the input. */
  hint?: string;
}

export function SettingField({ field, value, onValue, disabled, hint }: FieldProps) {
  const id = `setting-${field.key}`;
  const ref = useRef<TextInput>(null);

  switch (field.kind) {
    case 'toggle':
      return <Checkbox label={field.label} checked={value === 'on'} hint={hint} disabled={disabled}
                       onChecked={(on) => onValue(on ? 'on' : 'off')} />;
    case 'textarea':
      return <Writing id={id} label={field.label} value={value} onValue={onValue} disabled={disabled} list={field.key !== 'items'} />;
    case 'select':
      return (
        <label class="field" for={id}>
          <span>{field.label}</span>
          <select id={id} value={value} disabled={disabled} onChange={(e) => onValue(e.currentTarget.value)}>
            {(field.options ?? []).map(([option, label]) => (
              <option key={option} value={option}>{label}</option>
            ))}
          </select>
          {hint && <small class="muted">{hint}</small>}
        </label>
      );
    case 'colour':
      return (
        <label class="field" for={id}>
          <span>{field.label}</span>
          <span class="colour-field">
            <input id={id} type="color" value={value} disabled={disabled} onInput={(e) => onValue(e.currentTarget.value)} />
            <code>{value}</code>
          </span>
          {hint && <small class="muted">{hint}</small>}
        </label>
      );
    case 'number':
      return (
        <label class="field" for={id}>
          <span>{field.label}</span>
          <input
            id={id}
            type="number"
            min={field.min}
            max={field.max}
            value={value}
            disabled={disabled}
            onInput={(e) => onValue(e.currentTarget.value)}
          />
          {hint && <small class="muted">{hint}</small>}
        </label>
      );
    case 'image':
      return <ImageField id={id} label={field.label} value={value} onValue={onValue} disabled={disabled}
                         hint={hint ?? (field.fallback === 'brand.logo' ? 'Leave empty to use the logo from Brand & style.' : undefined)} />;
    case 'url':
      return (
        <label class="field" for={id}>
          <span>{field.label}</span>
          <input
            id={id}
            type="url"
            placeholder="https://…"
            value={value}
            disabled={disabled}
            onInput={(e) => onValue(e.currentTarget.value)}
          />
          {hint && <small class="muted">{hint}</small>}
        </label>
      );
    default:
      return (
        <div class="field">
          <div class="field__head">
            <label for={id}>{field.label}</label>
            {!disabled && NAMED.has(field.key) && <MergeTagMenu target={() => ref.current} onValue={onValue} />}
          </div>
          <input
            id={id}
            ref={ref as RefObject<HTMLInputElement>}
            type="text"
            value={value}
            disabled={disabled}
            onInput={(e) => onValue(e.currentTarget.value)}
          />
          {hint && <small class="muted">{hint}</small>}
        </div>
      );
  }
}

interface ImageFieldProps {
  id: string;
  label: string;
  value: string;
  onValue: (value: string) => void;
  disabled?: boolean;
  hint?: string;
}

/** An image: upload one (it's resized for email), or paste the address of a hosted image. */
export function ImageField({ id, label, value, onValue, disabled, hint }: ImageFieldProps) {
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const choose = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      onValue((await upload<Asset>('/assets', file)).url);
    } catch (e) {
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  };

  const [pasting, setPasting] = useState(false);

  return (
    <div class="field">
      <label for={id}>{label}</label>
      <div class="picture-field" onDragOver={(e) => e.preventDefault()}
           onDrop={(e) => {
             e.preventDefault();
             if (!disabled) void choose(e.dataTransfer?.files[0]);
           }}>
        {value ? <img class="picture-field__thumb" src={value} alt="" /> : <span class="picture-field__none" aria-hidden="true">🖼</span>}
        <div class="picture-field__do">
          <button type="button" id={id} class="btn" disabled={disabled || busy} onClick={() => file.current?.click()}>
            {busy ? 'Adding…' : value ? 'Change picture' : 'Choose a picture'}
          </button>
          <input
            ref={file}
            type="file"
            accept="image/jpeg,image/png,image/gif,image/webp"
            hidden
            onChange={(e) => {
              void choose(e.currentTarget.files?.[0]);
              e.currentTarget.value = '';
            }}
          />
          {!disabled && (
            <span class="picture-field__links">
              {value && <button type="button" class="link-button" onClick={() => onValue('')}>Remove</button>}
              <button type="button" class="link-button" aria-expanded={pasting} onClick={() => setPasting(!pasting)}>Use a web address</button>
            </span>
          )}
        </div>
      </div>
      {pasting && (
        <input type="url" aria-label="Web address of the picture" placeholder="https://…" value={value} disabled={disabled}
               onInput={(e) => onValue(e.currentTarget.value)} />
      )}
      {hint && <small class="muted">{hint}</small>}
      {error && <small class="field__error">{error}</small>}
    </div>
  );
}

/** A box for writing in, with buttons for what would otherwise be typed as marks. */
function Writing({ id, label, value, onValue, disabled, list }: {
  id: string; label: string; value: string; onValue: (value: string) => void; disabled?: boolean; list: boolean;
}) {
  const box = useRef<HTMLTextAreaElement>(null);
  /** The words being made into a link, while its address is typed. */
  const [linking, setLinking] = useState<{ start: number; end: number } | null>(null);
  const [address, setAddress] = useState('https://');
  const linkBox = useRef<HTMLInputElement>(null);
  useLayoutEffect(() => linkBox.current?.focus(), [linking]);

  const put = (next: string, start: number, end: number) => {
    onValue(next);
    requestAnimationFrame(() => {
      box.current?.focus();
      box.current?.setSelectionRange(start, end);
    });
  };
  const spot = () => ({ start: box.current?.selectionStart ?? value.length, end: box.current?.selectionEnd ?? value.length });
  const around = (mark: string, sample: string) => {
    const { start, end } = spot();
    const words = value.slice(start, end);
    const inside = words.trim() || sample;
    const lead = words.length - words.trimStart().length;
    const from = start + (words.trim() ? lead : 0);
    put(value.slice(0, from) + mark + inside + mark + value.slice(words.trim() ? from + inside.length : end), from + mark.length, from + mark.length + inside.length);
  };
  const bullets = () => {
    const { start, end } = spot();
    const from = value.lastIndexOf('\n', start - 1) + 1;
    const lines = value.slice(from, end) || 'First point';
    const made = (from > 0 && value[from - 2] !== '\n' ? '\n' : '') + lines.split('\n').map((l) => (l.startsWith('- ') ? l : `- ${l}`)).join('\n');
    put(value.slice(0, from) + made + value.slice(Math.max(end, from)), from + made.length, from + made.length);
  };
  const link = () => {
    if (!linking) return;
    let words = value.slice(linking.start, linking.end).trim() || 'click here';
    let { start, end } = linking;
    for (const mark of ['**', '*']) {  // bold or italic words: the marks go inside the link
      if (value.slice(start - mark.length, start) === mark && value.slice(end, end + mark.length) === mark) {
        words = mark + words + mark;
        start -= mark.length;
        end += mark.length;
      }
    }
    const made = `[${words}](${address.trim()})`;
    setLinking(null);
    put(value.slice(0, start) + made + value.slice(end), start + made.length, start + made.length);
  };

  return (
    <div class="field">
      <div class="field__head">
        <label for={id}>{label}</label>
        {!disabled && <MergeTagMenu target={() => box.current} onValue={onValue} />}
      </div>
      {!disabled && !linking && list && (
        <div class="writing-tools" role="toolbar" aria-label="Formatting" onMouseDown={(e) => e.preventDefault()}>
          <button type="button" title="Bold" aria-label="Bold" onClick={() => around('**', 'bold words')}><b>B</b></button>
          <button type="button" title="Italic" aria-label="Italic" onClick={() => around('*', 'slanted words')}><i>I</i></button>
          <button type="button" title="Make the selected words a link" onClick={() => { setAddress('https://'); setLinking(spot()); }}>🔗 Link</button>
          <button type="button" title="Make a list with dots" onClick={bullets}>• List</button>
        </div>
      )}
      {linking && (
        <div class="writing-tools writing-tools--link">
          <input type="url" aria-label="Web address to link to" value={address} ref={linkBox}
                 onInput={(e) => setAddress(e.currentTarget.value)}
                 onKeyDown={(e) => {
                   if (e.key === 'Enter') { e.preventDefault(); link(); }
                   if (e.key === 'Escape') setLinking(null);
                 }} />
          <button type="button" onClick={link}>Add</button>
          <button type="button" aria-label="Don't add a link" onClick={() => setLinking(null)}>×</button>
        </div>
      )}
      <textarea id={id} ref={box} value={value} disabled={disabled} onInput={(e) => onValue(e.currentTarget.value)} />
    </div>
  );
}
