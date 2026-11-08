import { useEffect, useId, useState, type ReactNode } from 'react';

/**
 * The editor's small controls. They exist so that the editor reads as the
 * structure of a protocol and not as a wall of `<label>`s, and so that every
 * field has a visible label, a hint where the rule is not obvious, and the
 * dashboard's own input styling (`fld__v`).
 */

export function Field({
  label,
  hint,
  children,
  htmlFor,
}: {
  label: string;
  hint?: ReactNode;
  children: ReactNode;
  htmlFor?: string;
}) {
  return (
    <span className="fld ed-fld">
      <label className="fld__l" htmlFor={htmlFor}>
        {label}
      </label>
      {children}
      {hint && <span className="dep__note">{hint}</span>}
    </span>
  );
}

export function Text({
  label,
  value,
  onChange,
  hint,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: ReactNode;
  placeholder?: string;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} htmlFor={id}>
      <input
        id={id}
        className="fld__v"
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    </Field>
  );
}

/** The words a call fills in. Buttons rather than a reference table: the author is
 *  mid-sentence, and a token typed from memory is the typo the check then has to catch. */
const FILLED_IN = [
  { token: '{patient}', what: 'their first name' },
  { token: '{practitioner}', what: 'the clinician who sends the call' },
  { token: '{visit_date}', what: 'the day of the visit, e.g. Thursday 15 October' },
] as const;

export function Placeholders({ onInsert }: { onInsert: (token: string) => void }) {
  return (
    <span className="ed-chips">
      {FILLED_IN.map((p) => (
        <button
          key={p.token}
          type="button"
          className="studio-btn"
          title={`Filled in on the call with ${p.what}`}
          onClick={() => onInsert(p.token)}
        >
          {p.token}
        </button>
      ))}
    </span>
  );
}

export function Area({
  label,
  value,
  onChange,
  hint,
  rows = 3,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: ReactNode;
  rows?: number;
  placeholder?: string;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} htmlFor={id}>
      <textarea
        id={id}
        className="fld__v ed-area"
        rows={rows}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
    </Field>
  );
}

export function Pick<T extends string>({
  label,
  value,
  options,
  onChange,
  hint,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
  hint?: ReactNode;
}) {
  const id = useId();
  return (
    <Field label={label} hint={hint} htmlFor={id}>
      <select
        id={id}
        className="fld__v"
        value={value}
        onChange={(e) => onChange(e.target.value as T)}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Field>
  );
}

export function Tick({
  label,
  checked,
  onChange,
  hint,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
  hint?: ReactNode;
}) {
  return (
    <label className="ed-tick">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {label}
        {hint && <span className="dep__note">{hint}</span>}
      </span>
    </label>
  );
}

/** One value per line. Kept as text while typing, so a trailing newline is not
 *  eaten before the next word arrives. */
export function Lines({
  label,
  value,
  onChange,
  hint,
  rows = 3,
  placeholder,
}: {
  label: string;
  value: string[];
  onChange: (value: string[]) => void;
  hint?: ReactNode;
  rows?: number;
  placeholder?: string;
}) {
  const parse = (text: string) =>
    text
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean);
  const [text, setText] = useState(value.join('\n'));

  // The draft can change underneath (restored, reordered); take it when it no
  // longer matches what is in the box.
  useEffect(() => {
    if (parse(text).join('\n') !== value.join('\n')) setText(value.join('\n'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  return (
    <Area
      label={label}
      hint={hint}
      rows={rows}
      placeholder={placeholder}
      value={text}
      onChange={(next) => {
        setText(next);
        onChange(parse(next));
      }}
    />
  );
}

/** Choice values as chips. Enter adds, × removes. */
export function Chips({
  label,
  value,
  onChange,
  hint,
}: {
  label: string;
  value: string[];
  onChange: (value: string[]) => void;
  hint?: ReactNode;
}) {
  const [pending, setPending] = useState('');
  const id = useId();
  const add = () => {
    const next = pending.trim();
    if (next && !value.includes(next)) onChange([...value, next]);
    setPending('');
  };
  return (
    <Field label={label} hint={hint} htmlFor={id}>
      <span className="ed-chips">
        {value.map((v) => (
          <span className="pill pill--accent" key={v}>
            {v}
            <button
              type="button"
              className="ed-x"
              aria-label={`Remove ${v}`}
              onClick={() => onChange(value.filter((x) => x !== v))}
            >
              ×
            </button>
          </span>
        ))}
        <input
          id={id}
          className="fld__v ed-chip-in"
          value={pending}
          placeholder="add a value, press Enter"
          onChange={(e) => setPending(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              add();
            }
          }}
          onBlur={add}
        />
      </span>
    </Field>
  );
}

/** Up, down, remove: the whole of reordering. */
export function Reorder({
  index,
  count,
  onMove,
  onRemove,
  what,
}: {
  index: number;
  count: number;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
  what: string;
}) {
  return (
    <span className="ed-order">
      <button
        type="button"
        className="icon-btn"
        disabled={index === 0}
        aria-label={`Move ${what} up`}
        onClick={() => onMove(-1)}
      >
        ↑
      </button>
      <button
        type="button"
        className="icon-btn"
        disabled={index === count - 1}
        aria-label={`Move ${what} down`}
        onClick={() => onMove(1)}
      >
        ↓
      </button>
      <button type="button" className="icon-btn" aria-label={`Remove ${what}`} onClick={onRemove}>
        ✕
      </button>
    </span>
  );
}

export function Block({
  title,
  aside,
  children,
}: {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="panel ed-block">
      <div className="toolbar">
        <span className="toolbar__t">{title}</span>
        <span className="grow" />
        {aside}
      </div>
      <div className="ed-body">{children}</div>
    </section>
  );
}
