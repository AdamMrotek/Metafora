import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  DraftQuestion,
  DraftQuestionFlag,
  DraftRedFlag,
  DraftSection,
  ProtocolDraft,
  StudioCheck,
} from '@metafora/contracts';
import { post } from '../api.ts';

/**
 * The draft an author is editing, and what the server makes of it.
 *
 * The draft lives in the browser and nowhere else: `localStorage` is a
 * convenience so a closed tab does not lose an hour's work, and publishing is
 * the only write the server ever sees. Every read and write of storage is
 * wrapped, because it can throw (private windows, blocked site data) and the
 * editor has to work without it.
 */

// ─── shapes ──────────────────────────────────────────────────────────────────

export const blankFlag = (): DraftQuestionFlag => ({
  label: '',
  action: 'soft_review',
  provingAnswer: '',
});

export const blankQuestion = (): DraftQuestion => ({
  ask: '',
  label: '',
  fieldKey: '',
  capture: { type: 'text' },
  expectsContent: false,
  mustCapture: true,
  flags: [],
});

export const blankSection = (): DraftSection => ({ title: '', questions: [blankQuestion()] });

export const blankRedFlag = (): DraftRedFlag => ({
  label: '',
  patterns: [],
  action: 'soft_review',
  provingUtterance: '',
});

export const blankDraft = (): ProtocolDraft => ({
  label: '',
  clinician: { name: '', initials: '', practice: '', context: '' },
  sections: [{ title: 'Questions', questions: [blankQuestion()] }],
  redFlags: [],
  closingFlags: [],
  urgent: { timeoutMinutes: 15 },
  reportRules: [],
  tests: [],
});

// ─── immutable list edits ────────────────────────────────────────────────────

export const replaceAt = <T>(list: T[], index: number, value: T): T[] =>
  list.map((item, i) => (i === index ? value : item));

export const removeAt = <T>(list: T[], index: number): T[] => list.filter((_, i) => i !== index);

/** Swap with the neighbour. Up/down buttons and not drag and drop, on purpose:
 *  they work with a keyboard and on a phone, and there is nothing to get wrong. */
export function move<T>(list: T[], index: number, by: -1 | 1): T[] {
  const to = index + by;
  if (to < 0 || to >= list.length) return list;
  const next = [...list];
  [next[index], next[to]] = [next[to]!, next[index]!];
  return next;
}

/** `"Able to attend"` -> `able_to_attend`. A suggestion for the field key, which
 *  the server then holds to the same rule. */
export const snake = (text: string): string =>
  text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .replace(/^[0-9]+/, '')
    .slice(0, 40)
    .replace(/_+$/, '');

// ─── storage ─────────────────────────────────────────────────────────────────

const KEY = (name: string) => `metafora.studio.draft.${name}`;

function load(name: string): ProtocolDraft | null {
  try {
    const raw = window.localStorage.getItem(KEY(name));
    return raw ? (JSON.parse(raw) as ProtocolDraft) : null;
  } catch {
    return null;
  }
}

function save(name: string, draft: ProtocolDraft): void {
  try {
    window.localStorage.setItem(KEY(name), JSON.stringify(draft));
  } catch {
    /* a convenience, not a requirement */
  }
}

export function forget(name: string): void {
  try {
    window.localStorage.removeItem(KEY(name));
  } catch {
    /* nothing to forget */
  }
}

/**
 * The draft state. `start` is what to open when no saved draft exists (a blank
 * one, or a published version fetched for "new version from this"); `name` keys
 * the saved copy so two different starting points do not overwrite each other.
 */
export function useDraft(name: string, start: ProtocolDraft | null) {
  const [draft, setDraft] = useState<ProtocolDraft | null>(() => load(name) ?? start);
  const [restored] = useState(() => load(name) !== null);

  // `start` can arrive after mount (it is fetched); take it once, and only if
  // nothing was restored from storage.
  const seeded = useRef(draft !== null);
  useEffect(() => {
    if (!seeded.current && start) {
      seeded.current = true;
      setDraft(start);
    }
  }, [start]);

  useEffect(() => {
    if (!draft) return;
    const timer = setTimeout(() => save(name, draft), 400);
    return () => clearTimeout(timer);
  }, [name, draft]);

  const update = useCallback(
    (change: (current: ProtocolDraft) => ProtocolDraft) =>
      setDraft((current) => (current ? change(current) : current)),
    [],
  );

  return { draft, update, restored, reset: (next: ProtocolDraft) => setDraft(next) };
}

// ─── the server's opinion ────────────────────────────────────────────────────

export type Checked =
  | { state: 'idle' }
  | { state: 'checking'; last?: StudioCheck }
  | { state: 'done'; check: StudioCheck }
  | { state: 'failed'; message: string; last?: StudioCheck };

/** Debounced `POST /studio/validate`. A response for a draft that has since
 *  changed is dropped, so a slow answer cannot overwrite a newer one. */
export function useCheck(draft: ProtocolDraft | null, delay = 600): Checked {
  const [checked, setChecked] = useState<Checked>({ state: 'idle' });
  const latest = useRef(0);

  useEffect(() => {
    if (!draft) return;
    const mine = ++latest.current;
    setChecked((c) => ({
      state: 'checking',
      last: c.state === 'done' ? c.check : 'last' in c ? c.last : undefined,
    }));
    const timer = setTimeout(() => {
      post<StudioCheck>('/studio/validate', draft)
        .then((check) => {
          if (mine === latest.current) setChecked({ state: 'done', check });
        })
        .catch((error: Error) => {
          if (mine === latest.current)
            setChecked((c) => ({
              state: 'failed',
              message: error.message,
              last: c.state === 'done' ? c.check : 'last' in c ? c.last : undefined,
            }));
        });
    }, delay);
    return () => clearTimeout(timer);
  }, [draft, delay]);

  return checked;
}

export const verdict = (checked: Checked): StudioCheck | undefined =>
  checked.state === 'done' ? checked.check : 'last' in checked ? checked.last : undefined;
