/**
 * Left panel: the blocks to add, and the email's blocks in order. Two columns of big buttons;
 * a long email's order comes a page at a time.
 */

import { useEffect, useLayoutEffect, useRef, useState } from 'preact/hooks';
import type { CampaignDocument, SectionLibrary } from '../api';
import { summary } from './model';

const GROUPS: Array<[label: string, types: string[]]> = [
  ['Words', ['text', 'hero', 'columns', 'quote', 'contents']],
  ['Pictures', ['image', 'imageText', 'heroImage', 'video']],
  ['Get people to act', ['button', 'offer', 'event', 'products']],
  ['Top, bottom and gaps', ['header', 'footer', 'social', 'unsubscribe', 'divider', 'spacer']],
];

export function AddBlocks({ library, onAdd }: { library: SectionLibrary; onAdd: (type: string) => void }) {
  const known = new Set(GROUPS.flatMap(([, types]) => types));
  const others = Object.keys(library.sections).filter((t) => !known.has(t));
  const groups: typeof GROUPS = others.length ? [...GROUPS, ['Others', others]] : GROUPS;
  return (
    <div class="blocks">
      {groups.map(([label, types]) => (
        <section key={label}>
          <h3 class="blocks__title">{label}</h3>
          <div class="blocks__grid">
            {types.map((type) => {
              const definition = library.sections[type];
              return definition && (
                <button key={type} type="button" class="block-tile" onClick={() => onAdd(type)} title={`Add “${definition.label}” to your email`}>
                  <span class="block-tile__icon" aria-hidden="true">{definition.icon}</span>
                  <span>{definition.label}</span>
                </button>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}

const ROW = 40;

export function BlockOrder({ document, library, selected, readOnly, onSelect, onMove, onDuplicate, onDelete }: {
  document: CampaignDocument;
  library: SectionLibrary;
  selected: string | null;
  readOnly: boolean;
  onSelect: (id: string) => void;
  onMove: (id: string, index: number) => void;
  onDuplicate: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  const [dragging, setDragging] = useState<string | null>(null);
  const [dropIndex, setDropIndex] = useState<number | null>(null);
  const [page, setPage] = useState(0);
  const [fits, setFits] = useState(10);
  const room = useRef<HTMLDivElement>(null);
  const { sections } = document;

  useLayoutEffect(() => {
    const box = room.current;
    if (!box) return;
    const measure = () => setFits(Math.max(4, Math.floor(box.clientHeight / ROW)));
    const watch = new ResizeObserver(measure);
    watch.observe(box);
    measure();
    return () => watch.disconnect();
  }, []);
  const pages = Math.max(1, Math.ceil(sections.length / fits));
  const at = Math.min(page, pages - 1);
  const index = sections.findIndex((s) => s.id === selected);
  useEffect(() => {
    if (index >= 0) setPage(Math.floor(index / fits));
  }, [index, fits]);

  const drop = () => {
    if (dragging !== null && dropIndex !== null) {
      const from = sections.findIndex((s) => s.id === dragging);
      onMove(dragging, from < dropIndex ? dropIndex - 1 : dropIndex);
    }
    setDragging(null);
    setDropIndex(null);
  };

  return (
    <div class="order">
      <div class="order__room" ref={room}>
        <ol class="outline__list" onDragOver={(e) => e.preventDefault()} onDrop={drop}>
          {sections.slice(at * fits, (at + 1) * fits).map((section, n) => {
            const i = at * fits + n;
            const definition = library.sections[section.type];
            return (
              <li
                key={section.id}
                class={dropIndex === i ? 'drop-before' : dropIndex === i + 1 && i === sections.length - 1 ? 'drop-after' : ''}
                draggable={!readOnly}
                onDragStart={(e) => {
                  setDragging(section.id);
                  e.dataTransfer?.setData('text/plain', section.id);
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
                  setDropIndex(e.clientY > box.top + box.height / 2 ? i + 1 : i);
                }}
                onDragEnd={() => {
                  setDragging(null);
                  setDropIndex(null);
                }}
              >
                <button type="button" aria-pressed={selected === section.id} onClick={() => onSelect(section.id)}
                        class={`order__item${selected === section.id ? ' is-selected' : ''}${dragging === section.id ? ' is-dragging' : ''}`}>
                  <span class="order__icon" aria-hidden="true">{definition?.icon ?? '?'}</span>
                  <span class="order__name"><strong>{definition?.label ?? section.type}</strong> {summary(section, definition)}</span>
                </button>
              </li>
            );
          })}
        </ol>
        {!sections.length && <p class="muted small">Nothing here yet. Choose Add.</p>}
      </div>
      {pages > 1 && (
        <div class="order__pager">
          <button type="button" class="btn" disabled={at === 0} onClick={() => setPage(at - 1)}>Back</button>
          <span class="muted small">{at + 1} of {pages}</span>
          <button type="button" class="btn" disabled={at === pages - 1} onClick={() => setPage(at + 1)}>Next</button>
        </div>
      )}
      {!readOnly && (
        <div class="order__actions">
          <button type="button" class="btn" disabled={index <= 0} onClick={() => onMove(selected!, index - 1)}>↑ Up</button>
          <button type="button" class="btn" disabled={index < 0 || index === sections.length - 1} onClick={() => onMove(selected!, index + 1)}>↓ Down</button>
          <button type="button" class="btn" disabled={index < 0} onClick={() => onDuplicate(selected!)}>Copy</button>
          <button type="button" class="btn btn--danger" disabled={index < 0} onClick={() => onDelete(selected!)}>Delete</button>
        </div>
      )}
    </div>
  );
}
