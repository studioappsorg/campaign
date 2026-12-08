/**
 * The email editor. The email is in the middle: click any part of it to change it. On the left,
 * blocks to add; on the right, the part that's selected, the email's look and its subject.
 * Only the email scrolls. Every change saves itself a moment after it's made, and can be undone.
 */

import { useCallback, useEffect, useRef, useState } from 'preact/hooks';
import { api, type Campaign, type SectionLibrary } from '../api';
import { AppBar } from '../nav';
import { Link, navigate, onLeave } from '../router';
import { Button, describe, Notice } from '../ui';
import { useEmailScheme } from '../theme';
import { useSession } from '../session';
import { AddBlocks, BlockOrder } from './Blocks';
import { fieldAt, type Clicked } from './groups';
import { useHistory } from './history';
import { BlockPanel, LookPanel, PartTabs, SubjectPanel, type Details, type GoTo } from './Inspector';
import { createSection, duplicate, insertAfter, moveTo, remove, updateSetting } from './model';
import { Preview } from './Preview';
import { Splitter, usePanelWidths } from './Splitter';
import { isBoolean, oneOf, usePref } from '../prefs';

const SAVE_DELAY_MS = 800;
type SaveState = 'saved' | 'pending' | 'saving' | 'error';

export function CampaignEditor({ campaignId }: { campaignId: string }) {
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [library, setLibrary] = useState<SectionLibrary | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api<Campaign>(`/campaigns/${campaignId}`), api<SectionLibrary>('/sections')])
      .then(([c, l]) => {
        setCampaign(c);
        setLibrary(l);
      })
      .catch((e: unknown) => setLoadError(describe(e)));
  }, [campaignId]);

  if (loadError) {
    return (
      <div class="editor">
        <AppBar />
        <div class="editor-message">
          <Notice tone="error">{loadError}</Notice>
          <Link href="/campaigns">← Back to campaigns</Link>
        </div>
      </div>
    );
  }
  if (!campaign || !library) {
    return (
      <div class="editor">
        <AppBar />
        <p class="editor-message muted">Opening the editor…</p>
      </div>
    );
  }
  return <Editor initial={campaign} library={library} />;
}

function Editor({ initial, library }: { initial: Campaign; library: SectionLibrary }) {
  const readOnly = initial.status !== 'draft';
  const { session } = useSession();
  const { document, change: setDocument, undo, redo, canUndo, canRedo } = useHistory(initial.document);
  const [details, setDetails] = useState<Details>({
    name: initial.name, subject: initial.subject, preheader: initial.preheader,
  });
  const [selected, setSelected] = useState<string | null>(initial.document.sections[0]?.id ?? null);
  const [left, setLeft] = useState<'add' | 'order'>(readOnly ? 'order' : 'add');
  const [right, setRight] = useState<'block' | 'look' | 'subject'>('block');
  const [goTo, setGoTo] = useState<GoTo | null>(null);
  const [message, setMessage] = useState<{ words: string; undo?: boolean; bad?: boolean } | null>(null);
  const [testing, setTesting] = useState(false);
  const [hint, setHint] = usePref('editor-hint', true, isBoolean);
  // How you last previewed is how the next campaign opens.
  const [device, setDevice] = usePref('editor-device', 'desktop', oneOf('desktop', 'mobile'));
  // The email's light or dark version, whichever mode the app is in. Brand & style → Colours can
  // show the other one, to change its colours.
  const [scheme, setScheme] = useEmailScheme();
  const [saveState, setSaveState] = useState<SaveState>('saved');
  const [saveError, setSaveError] = useState<string | null>(null);
  const firstRender = useRef(true);

  // Autosave a moment after the last change.
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const save = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setSaveState('saving');
    try {
      await api(`/campaigns/${initial.id}`, 'PATCH', { ...details, name: details.name || 'Untitled campaign', document });
      setSaveState('saved');
      setSaveError(null);
    } catch (e) {
      setSaveState('error');
      setSaveError(describe(e));
      throw e;
    }
  }, [document, details, initial.id]);

  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    if (readOnly) return;
    setSaveState('pending');
    timer.current = setTimeout(() => void save().catch(() => undefined), SAVE_DELAY_MS);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [save, readOnly]);

  // Leaving the editor saves anything still waiting: within the app (the logo, the menu,
  // Send…) the next screen opens once it's saved; the browser's Back button can't wait,
  // so the save is just sent on its way.
  const pending = useRef({ save, waiting: false });
  pending.current = { save, waiting: saveState === 'pending' || saveState === 'saving' };
  useEffect(() => {
    const flush = () => (pending.current.waiting ? pending.current.save() : undefined);
    const removeGuard = onLeave(flush);
    return () => {
      removeGuard();
      if (pending.current.waiting) void pending.current.save().catch(() => undefined);
    };
  }, []);

  const body = useRef<HTMLDivElement>(null);
  const { widths, resize } = usePanelWidths(body);

  const goSend = () => navigate(`/campaigns/${initial.id}/send`);  // saves first (see onLeave above)

  // Warn before leaving with unsaved changes.
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (saveState === 'pending' || saveState === 'saving') event.preventDefault();
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [saveState]);

  const select = (id: string, clicked?: Clicked) => {
    setSelected(id);
    setRight('block');
    const section = document.sections.find((x) => x.id === id);
    const definition = section && library.sections[section.type];
    const key = clicked && section && definition ? fieldAt(section, definition, clicked) : null;
    if (key) setGoTo((g) => ({ key, turn: (g?.turn ?? 0) + 1 }));
  };

  const addBlock = (type: string) => {
    const definition = library.sections[type];
    if (!definition) return;
    const section = createSection(type, definition);
    setDocument((doc) => insertAfter(doc, section, selected));
    setSelected(section.id);
    setRight('block');
  };
  const copyBlock = (id: string) => {
    const [next, copyId] = duplicate(document, id);
    setDocument(next);
    select(copyId);
  };
  const deleteBlock = (id: string) => {
    const index = document.sections.findIndex((x) => x.id === id);
    const next = remove(document, id);
    setDocument(next);
    setSelected(next.sections[Math.min(index, next.sections.length - 1)]?.id ?? null);
    setMessage({ words: 'Block deleted.', undo: true });
  };
  const move = (id: string, index: number) => setDocument((doc) => moveTo(doc, id, index));

  useEffect(() => {
    if (!message) return;
    const gone = setTimeout(() => setMessage(null), message.bad ? 12000 : 6000);
    return () => clearTimeout(gone);
  }, [message]);

  // Ctrl or Cmd + Z, except in a box being typed in, which has its own.
  useEffect(() => {
    if (readOnly) return;
    const key = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      if (e.target instanceof HTMLElement && e.target.closest('input, textarea, select')) return;
      const k = e.key.toLowerCase();
      if (k !== 'z' && k !== 'y') return;
      e.preventDefault();
      if (k === 'y' || e.shiftKey) redo(); else undo();
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [undo, redo, readOnly]);

  const sendTest = async () => {
    setTesting(true);
    try {
      if (pending.current.waiting) await pending.current.save();
      await api(`/campaigns/${initial.id}/test`, 'POST', { to: [session.user.email] });
      setMessage({ words: `Sent to ${session.user.email}. Check your inbox in a minute.` });
    } catch (e) {
      setMessage({ words: `The test didn't send: ${describe(e)}`, bad: true });
    } finally {
      setTesting(false);
    }
  };

  // Download the design and words as a template file, to reuse, share or send to the gallery.
  const saveAsTemplate = async () => {
    try {
      if (pending.current.waiting) await pending.current.save();  // export what's on screen
      const template = await api<{ id: string }>(`/campaigns/${initial.id}/template`);
      const url = URL.createObjectURL(new Blob([JSON.stringify(template, null, 2) + '\n'], { type: 'application/json' }));
      const link = Object.assign(window.document.createElement('a'), { href: url, download: `${template.id}.mstemplate.json` });
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      alert(`Couldn't save the template: ${describe(e)}`);
    }
  };

  const at = document.sections.findIndex((x) => x.id === selected);
  const tools = !readOnly && selected && at >= 0 && (
    <>
      <button type="button" title="Move up" aria-label="Move up" disabled={at === 0} onClick={() => move(selected, at - 1)}>↑</button>
      <button type="button" title="Move down" aria-label="Move down" disabled={at === document.sections.length - 1} onClick={() => move(selected, at + 1)}>↓</button>
      <button type="button" onClick={() => copyBlock(selected)}>Copy</button>
      <button type="button" onClick={() => deleteBlock(selected)}>Delete</button>
    </>
  );

  return (
    <div class="editor">
      <AppBar />
      <header class="editor__bar">
        <Link href="/campaigns" class="editor__back">← Campaigns</Link>
        <div class="editor__title">
          <strong>{details.name || 'Untitled campaign'}</strong>
          <SaveStatus state={readOnly ? 'readonly' : saveState} />
        </div>
        <div class="editor__controls">
          {!readOnly && (
            <div class="segmented" role="group" aria-label="Undo and redo">
              <button type="button" disabled={!canUndo} onClick={undo} title="Take back the last change">↶ Undo</button>
              <button type="button" disabled={!canRedo} onClick={redo} title="Put it back" aria-label="Redo">↷</button>
            </div>
          )}
          <div class="segmented" role="group" aria-label="See it on">
            <button type="button" class={device === 'desktop' ? 'is-active' : ''} aria-pressed={device === 'desktop'} onClick={() => setDevice('desktop')}>Computer</button>
            <button type="button" class={device === 'mobile' ? 'is-active' : ''} aria-pressed={device === 'mobile'} onClick={() => setDevice('mobile')}>Phone</button>
          </div>
          {!readOnly && <Button busy={testing} onClick={() => void sendTest()}>Send me a test</Button>}
          {readOnly
            ? <Link href={`/campaigns/${initial.id}/report`} class="btn btn--plain">Report</Link>
            : <Button variant="primary" onClick={goSend}>Next: send →</Button>}
        </div>
      </header>

      {readOnly && (
        <div class="editor__notice">
          <Notice>This campaign is {initial.status}, so it can't be changed. You're seeing what was sent.</Notice>
        </div>
      )}
      {saveError && (
        <div class="editor__notice">
          <Notice tone="error">Couldn't save: {saveError}</Notice>
        </div>
      )}

      <div class="editor__body" ref={body}
           style={`--left: ${widths.left}px; --right: ${widths.right}px`}>
        <aside class="editor__panel editor__panel--left" aria-label="Blocks">
          {!readOnly && <PartTabs label="Blocks" parts={[['add', '＋ Add'], ['order', '☰ Order']]} at={left} onPart={setLeft} />}
          {left === 'add'
            ? <AddBlocks library={library} onAdd={addBlock} />
            : <BlockOrder document={document} library={library} selected={selected} readOnly={readOnly}
                          onSelect={select} onMove={move} onDuplicate={copyBlock} onDelete={deleteBlock} />}
        </aside>
        <Splitter side="left" width={widths.left} onResize={(w) => resize('left', w)} label="Resize the sections panel" />

        <main class="editor__canvas" style={{ background: document.brand[scheme].outer, ...scrollbarFor(document.brand[scheme].outer) }}>
          {hint && !readOnly && (
            <p class="canvas-hint">
              <strong>Click anything in the email to change it.</strong>
              <button type="button" onClick={() => setHint(false)}>Got it</button>
            </p>
          )}
          <Preview
            document={document}
            subject={details.subject}
            preheader={details.preheader}
            scheme={scheme}
            device={device}
            selected={selected}
            onSelect={select}
            tools={tools || undefined}
          />
        </main>

        <Splitter side="right" width={widths.right} onResize={(w) => resize('right', w)} label="Resize the settings panel" />
        <aside class="editor__panel editor__panel--right" aria-label="Change it">
          <PartTabs label="What to change" at={right} onPart={setRight}
                    parts={[['block', '✎ Edit'], ['look', '🎨 Look'], ['subject', details.subject.trim() || readOnly ? '✉ Subject' : <>✉ Subject <span class="dot" title="Needs a subject line" /></>]]} />
          {right === 'subject' && (
            <SubjectPanel details={details} from={initial.from_name || session.account?.name || ''} readOnly={readOnly}
                          onChange={(change) => setDetails((d) => ({ ...d, ...change }))} onSaveTemplate={() => void saveAsTemplate()} />
          )}
          {right === 'look' && (
            <LookPanel document={document} library={library} scheme={scheme} readOnly={readOnly}
                       onChange={setDocument} onScheme={setScheme} />
          )}
          {right === 'block' && (
            <BlockPanel document={document} library={library} sectionId={selected} readOnly={readOnly} goTo={goTo}
                        onSetting={(key, value) => selected && setDocument((doc) => updateSetting(doc, selected, key, value))} />
          )}
        </aside>
      </div>
      {message && (
        <div class={`editor-message-bar${message.bad ? ' is-bad' : ''}`} role="status">
          {message.words}
          {message.undo && <button type="button" onClick={() => { undo(); setMessage(null); }}>Undo</button>}
          <button type="button" aria-label="Close" onClick={() => setMessage(null)}>×</button>
        </div>
      )}
    </div>
  );
}

function SaveStatus({ state }: { state: SaveState | 'readonly' }) {
  const text = { saved: 'All changes saved', pending: 'Unsaved changes', saving: 'Saving…', error: 'Not saved', readonly: 'Read only' }[state];
  return <span class={`save-status save-status--${state}`} role="status">{text}</span>;
}

/** The canvas shows the email's own background, so its scrollbar is shaded to suit
 * that colour, not Campaign's light or dark theme. */
function scrollbarFor(background: string): Record<string, string> {
  const hex = /^#[0-9a-f]{6}$/i.test(background) ? background : '#ffffff';
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255) as [number, number, number];
  const light = 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.5;
  return light
    ? { '--ui-scrollbar': 'rgba(15, 23, 42, .22)', '--ui-scrollbar-hover': 'rgba(15, 23, 42, .45)' }
    : { '--ui-scrollbar': 'rgba(226, 232, 240, .24)', '--ui-scrollbar-hover': 'rgba(226, 232, 240, .45)' };
}
