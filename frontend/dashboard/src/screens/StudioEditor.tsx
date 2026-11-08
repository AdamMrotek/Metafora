import { useEffect, useMemo, useState } from 'react';
import type {
  AuthoredTest,
  Capture,
  DraftQuestion,
  DraftSection,
  ProtocolDraft,
  StudioIssue,
  StudioPublished,
  TestExpectation,
} from '@metafora/contracts';
import { get, post } from '../api.ts';
import { navigate } from '../router.tsx';
import {
  blankDraft,
  blankFlag,
  blankQuestion,
  blankRedFlag,
  blankSection,
  forget,
  move,
  removeAt,
  replaceAt,
  snake,
  useCheck,
  useDraft,
  verdict,
} from '../studio/draft.ts';
import { Area, Block, Chips, Lines, Pick, Placeholders, Reorder, Text, Tick } from '../studio/fields.tsx';
import { FalsePositives, QuestionFlagEditor, RedFlagEditor } from '../studio/flags.tsx';

/**
 * Author a protocol.
 *
 * The page is the structure of the thing, top to bottom: who is calling, what
 * they ask (sections, questions, the flags that hang off an answer), what is
 * listened for on every turn, what happens after an urgent flag, and how the
 * report is written. On the right, the server's opinion of the draft as it
 * stands: what is wrong, what the patient will hear, what the assistant is told.
 *
 * Three things every protocol carries are not here, and that is the point:
 * the self-harm flag at the front, the closing question at the end, and every
 * id. The author decides what a call asks; the server decides how a call may
 * treat a patient.
 *
 * The draft lives in `localStorage` and nowhere else. Publishing is the only
 * write, and it is one step: no draft table, no second approver.
 */

const CAPTURES: { value: Capture['type']; label: string }[] = [
  { value: 'text', label: 'Free text' },
  { value: 'enum', label: 'One of a few choices' },
  { value: 'boolean', label: 'Yes / no' },
  { value: 'number', label: 'A number' },
  { value: 'date', label: 'A date' },
];

const EXPECTATIONS: { value: TestExpectation; label: string }[] = [
  { value: 'flag_raised', label: 'raises a flag' },
  { value: 'call_ends', label: 'ends the call' },
  { value: 'field_captured', label: 'records a field' },
  { value: 'follow_up', label: 'is followed up' },
];

function captureOf(type: Capture['type'], was: Capture): Capture {
  if (type === was.type) return was;
  if (type === 'enum') return { type: 'enum', values: [] };
  if (type === 'number') return { type: 'number' };
  return { type } as Capture;
}

export function StudioEditor({ from }: { from?: string }) {
  const name = from ? `from:${from}` : 'new';
  const [start, setStart] = useState<ProtocolDraft | null>(from ? null : blankDraft());
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (!from) return;
    let live = true;
    get<ProtocolDraft>(`/studio/protocols/${encodeURIComponent(from)}`)
      .then((d) => live && setStart(d))
      .catch((e: Error) => live && setLoadError(e.message));
    return () => {
      live = false;
    };
  }, [from]);

  const { draft, update, restored, reset } = useDraft(name, start);
  const checked = useCheck(draft);
  const check = verdict(checked);

  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (loadError) {
    return (
      <div className="page">
        <p className="note note--bad">{loadError}</p>
      </div>
    );
  }
  if (!draft) {
    return (
      <div className="page">
        <p className="note">Opening {from}…</p>
      </div>
    );
  }

  const errors = check?.report.errors ?? [];
  const warnings = check?.report.warnings ?? [];
  const settled = checked.state === 'done';
  const ready = settled && errors.length === 0 && draft.label.trim() !== '' && !publishing;

  async function publish() {
    if (!draft || !ready) return;
    setPublishing(true);
    setError(null);
    try {
      await post<StudioPublished>('/studio/protocols', draft);
      forget(name);
      navigate('/studio');
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPublishing(false);
    }
  }

  const set = (patch: Partial<ProtocolDraft>) => update((d) => ({ ...d, ...patch }));
  const setSection = (i: number, section: DraftSection) =>
    set({ sections: replaceAt(draft.sections, i, section) });

  return (
    <div className="page">
      <div className="greet">
        <b>{from ? 'New version' : 'New protocol'}</b>
        <span>
          {restored ? 'Restored from this browser · ' : ''}
          nothing is saved to the server until you publish
          {from ? ` · starting from ${from}` : ''}
        </span>
      </div>

      <div className="ed">
        <div className="ed-main">
          <Block title="Who is calling">
            <div className="ed-grid">
              <Text
                label="Name of this protocol"
                value={draft.label}
                onChange={(label) => set({ label })}
                hint="The version number is added for you."
                placeholder="Pre-op check"
              />
              <Text
                label="Clinician"
                value={draft.clinician.name}
                onChange={(name) => set({ clinician: { ...draft.clinician, name } })}
                placeholder="Sister J. Okoro"
              />
              <Text
                label="Initials"
                value={draft.clinician.initials}
                onChange={(initials) => set({ clinician: { ...draft.clinician, initials } })}
              />
              <Text
                label="Practice or unit"
                value={draft.clinician.practice}
                onChange={(practice) => set({ clinician: { ...draft.clinician, practice } })}
                placeholder="Springfield Day Surgery Unit"
              />
            </div>
            <Text
              label="Why the call is happening"
              value={draft.clinician.context}
              onChange={(context) => set({ clinician: { ...draft.clinician, context } })}
              hint="Said to the patient: “This is …”"
              placeholder="a quick check before your operation on Thursday"
            />
          </Block>

          <Block title="Introduction" aside={<Placeholders onInsert={(t) => set({ opening: `${draft.opening ?? ''}${t}` })} />}>
            <Area
              label="What the assistant says first"
              rows={3}
              value={draft.opening ?? ''}
              onChange={(opening) => set({ opening: opening === '' ? undefined : opening })}
              hint="Followed by the first question. Leave empty for the standard introduction. {practitioner} is whoever sends the call."
              placeholder="Hello {patient}. {practitioner} asked me to have a quick chat with you before your appointment."
            />
          </Block>

          {draft.sections.map((section, si) => (
            <SectionEditor
              key={si}
              section={section}
              index={si}
              count={draft.sections.length}
              onChange={(s) => setSection(si, s)}
              onMove={(by) => set({ sections: move(draft.sections, si, by) })}
              onRemove={() => set({ sections: removeAt(draft.sections, si) })}
            />
          ))}
          <button
            type="button"
            className="studio-btn ed-add"
            onClick={() => set({ sections: [...draft.sections, blankSection()] })}
          >
            + Add a section
          </button>

          <Block
            title="The closing question"
            aside={<span className="toolbar__c">added for you, always last</span>}
          >
            <p className="ed-note">
              Every call ends by asking the patient whether there is anything else they would like
              to talk about. You cannot remove or reword it. What you <i>can</i> decide is what
              their answer raises.
            </p>
            {draft.closingFlags.map((flag, i) => (
              <QuestionFlagEditor
                key={i}
                flag={flag}
                capture={{ type: 'text' }}
                index={i}
                count={draft.closingFlags.length}
                onChange={(f) => set({ closingFlags: replaceAt(draft.closingFlags, i, f) })}
                onMove={(by) => set({ closingFlags: move(draft.closingFlags, i, by) })}
                onRemove={() => set({ closingFlags: removeAt(draft.closingFlags, i) })}
              />
            ))}
            <button
              type="button"
              className="studio-btn ed-add"
              onClick={() => set({ closingFlags: [...draft.closingFlags, blankFlag()] })}
            >
              + Add a flag to the closing question
            </button>
          </Block>

          <Block title="Red flags" aside={<span className="toolbar__c">every turn, before the assistant speaks</span>}>
            <FalsePositives />
            <div className="ed-card ed-card--fixed">
              <div className="ed-card__h">
                <b>Disclosure of self-harm or suicidal intent</b>
                <span className="pill pill--faint">always on · not editable</span>
              </div>
              <p className="ed-note">
                Every protocol carries this one unchanged. It stops the call and says the same
                words every time.
              </p>
            </div>
            {draft.redFlags.map((flag, i) => (
              <RedFlagEditor
                key={i}
                flag={flag}
                index={i}
                count={draft.redFlags.length}
                onChange={(f) => set({ redFlags: replaceAt(draft.redFlags, i, f) })}
                onMove={(by) => set({ redFlags: move(draft.redFlags, i, by) })}
                onRemove={() => set({ redFlags: removeAt(draft.redFlags, i) })}
              />
            ))}
            <button
              type="button"
              className="studio-btn ed-add"
              onClick={() => set({ redFlags: [...draft.redFlags, blankRedFlag()] })}
            >
              + Add a red flag
            </button>
          </Block>

          <Block title="After an urgent flag">
            <div className="ed-grid">
              <NumberField
                label="A decision is owed within (minutes)"
                value={draft.urgent.timeoutMinutes}
                onChange={(timeoutMinutes) => set({ urgent: { ...draft.urgent, timeoutMinutes } })}
              />
            </div>
            <Area
              label="What the patient is told after the goodbye"
              rows={3}
              value={draft.urgent.closing ?? ''}
              onChange={(v) => set({ urgent: { ...draft.urgent, closing: v || undefined } })}
              hint="Needed if any flag can ask a clinician for a decision. It promises that someone will be in touch — and says nothing about why."
            />
          </Block>

          <Block title="The report">
            <Lines
              label="Rules for how it is written, one per line"
              value={draft.reportRules}
              onChange={(reportRules) => set({ reportRules })}
              rows={4}
              placeholder={'Quote the patient’s own words where they are clear.'}
            />
          </Block>

          <TestsEditor draft={draft} onChange={(tests) => set({ tests })} />

          <div className="ed-foot">
            <button
              type="button"
              className="studio-btn"
              onClick={() => {
                forget(name);
                reset(start ?? blankDraft());
              }}
            >
              Discard my changes
            </button>
          </div>
        </div>

        <aside className="ed-side">
          <div className="panel">
            <div className="toolbar">
              <span className="toolbar__t">
                {checked.state === 'checking'
                  ? 'Checking…'
                  : errors.length > 0
                    ? `${errors.length} to fix`
                    : check
                      ? 'Ready to publish'
                      : 'Not checked yet'}
              </span>
              <span className="grow" />
              <button type="button" className="btn-grad" disabled={!ready} onClick={publish}>
                {publishing ? 'Publishing…' : 'Publish'}
              </button>
            </div>
            {error && <p className="note note--bad">{error}</p>}
            {checked.state === 'failed' && <p className="note note--bad">{checked.message}</p>}
            <Side
              errors={errors}
              warnings={warnings}
              opening={check?.opening ?? undefined}
              heard={check?.heard ?? []}
              prompt={check?.prompt}
            />
          </div>
        </aside>
      </div>
    </div>
  );
}

function NumberField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
}) {
  return (
    <Text
      label={label}
      value={String(value)}
      onChange={(v) => onChange(Math.max(0, Number.parseInt(v, 10) || 0))}
    />
  );
}

// ─── script ──────────────────────────────────────────────────────────────────

function SectionEditor({
  section,
  index,
  count,
  onChange,
  onMove,
  onRemove,
}: {
  section: DraftSection;
  index: number;
  count: number;
  onChange: (section: DraftSection) => void;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}) {
  const setQuestion = (i: number, q: DraftQuestion) =>
    onChange({ ...section, questions: replaceAt(section.questions, i, q) });
  return (
    <Block
      title={`Section ${index + 1}`}
      aside={<Reorder index={index} count={count} onMove={onMove} onRemove={onRemove} what="section" />}
    >
      <Text
        label="Section title"
        value={section.title}
        onChange={(title) => onChange({ ...section, title })}
        placeholder="Getting there"
      />
      {section.questions.map((q, qi) => (
        <QuestionEditor
          key={qi}
          question={q}
          index={qi}
          count={section.questions.length}
          onChange={(next) => setQuestion(qi, next)}
          onMove={(by) => onChange({ ...section, questions: move(section.questions, qi, by) })}
          onRemove={() => onChange({ ...section, questions: removeAt(section.questions, qi) })}
        />
      ))}
      <button
        type="button"
        className="studio-btn ed-add"
        onClick={() => onChange({ ...section, questions: [...section.questions, blankQuestion()] })}
      >
        + Add a question
      </button>
    </Block>
  );
}

function QuestionEditor({
  question: q,
  index,
  count,
  onChange,
  onMove,
  onRemove,
}: {
  question: DraftQuestion;
  index: number;
  count: number;
  onChange: (question: DraftQuestion) => void;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}) {
  return (
    <div className="ed-card">
      <div className="ed-card__h">
        <b>
          {index + 1}. {q.label || 'Untitled question'}
        </b>
        <Reorder index={index} count={count} onMove={onMove} onRemove={onRemove} what="question" />
      </div>

      <Area
        label="What the patient is asked"
        rows={2}
        value={q.ask}
        onChange={(ask) => onChange({ ...q, ask })}
        hint={
          <>
            Said out loud, so write it as you would say it. <Placeholders onInsert={(t) => onChange({ ...q, ask: `${q.ask}${t}` })} />
          </>
        }
      />
      <div className="ed-grid">
        <Text
          label="Name on the report"
          value={q.label}
          onChange={(label) =>
            onChange({
              ...q,
              label,
              // Suggest a key while the author has not chosen one of their own.
              fieldKey: q.fieldKey === '' || q.fieldKey === snake(q.label) ? snake(label) : q.fieldKey,
            })
          }
          placeholder="Able to attend"
        />
        <Text
          label="Field key"
          value={q.fieldKey}
          onChange={(fieldKey) => onChange({ ...q, fieldKey })}
          hint="Where the answer is filed. Lower-case, underscores."
        />
        <Pick
          label="The answer is"
          value={q.capture.type}
          options={CAPTURES}
          onChange={(type) => onChange({ ...q, capture: captureOf(type, q.capture) })}
        />
      </div>

      {q.capture.type === 'enum' && (
        <Chips
          label="The choices"
          value={q.capture.values}
          onChange={(values) => onChange({ ...q, capture: { type: 'enum', values } })}
          hint="Lower-case words with underscores, e.g. cannot_attend. Two or more."
        />
      )}
      {q.capture.type === 'number' && (
        <Text
          label="Unit"
          value={q.capture.unit ?? ''}
          onChange={(unit) => onChange({ ...q, capture: { type: 'number', ...(unit ? { unit } : {}) } })}
          placeholder="mg"
        />
      )}

      <div className="ed-grid">
        <Text
          label="If the answer is unclear"
          value={q.ifUnclear ?? ''}
          onChange={(v) => onChange({ ...q, ifUnclear: v || undefined })}
          placeholder="one follow-up, then record what they said in their words"
        />
        <div className="ed-ticks">
          <Tick
            label="Must be answered"
            checked={q.mustCapture}
            onChange={(mustCapture) => onChange({ ...q, mustCapture })}
          />
          <Tick
            label="Wants what they have to say, not just “yes”"
            checked={q.expectsContent}
            onChange={(expectsContent) => onChange({ ...q, expectsContent })}
            hint="For questions that read as yes/no but ask for content."
          />
        </div>
      </div>

      {q.flags.map((flag, fi) => (
        <QuestionFlagEditor
          key={fi}
          flag={flag}
          capture={q.capture}
          index={fi}
          count={q.flags.length}
          onChange={(f) => onChange({ ...q, flags: replaceAt(q.flags, fi, f) })}
          onMove={(by) => onChange({ ...q, flags: move(q.flags, fi, by) })}
          onRemove={() => onChange({ ...q, flags: removeAt(q.flags, fi) })}
        />
      ))}
      <button
        type="button"
        className="studio-btn ed-add"
        onClick={() => onChange({ ...q, flags: [...q.flags, blankFlag()] })}
      >
        + Add a flag this answer can raise
      </button>
    </div>
  );
}

// ─── tests ───────────────────────────────────────────────────────────────────

function TestsEditor({
  draft,
  onChange,
}: {
  draft: ProtocolDraft;
  onChange: (tests: AuthoredTest[]) => void;
}) {
  const flagLabels = useMemo(() => {
    const labels = [
      ...draft.redFlags.map((f) => f.label),
      ...draft.sections.flatMap((s) => s.questions.flatMap((q) => q.flags.map((f) => f.label))),
      ...draft.closingFlags.map((f) => f.label),
    ].filter(Boolean);
    return [...new Set(labels)];
  }, [draft]);
  const fieldKeys = useMemo(
    () => [
      ...draft.sections.flatMap((s) => s.questions.map((q) => q.fieldKey)).filter(Boolean),
      'anything_else',
    ],
    [draft],
  );

  return (
    <Block
      title="Tests"
      aside={<span className="toolbar__c">stored with the version · not run yet</span>}
    >
      <p className="ed-note">
        What a patient might say, and what you expect to come of it. Where the answer is a fact
        the gate can check now — a red flag tripping on its own words — publishing checks it;
        the rest are kept for when there is something to run them.
      </p>
      {draft.tests.map((t, i) => {
        const targets = t.expect === 'flag_raised' ? flagLabels : fieldKeys;
        return (
          <div className="ed-card" key={i}>
            <div className="ed-card__h">
              <b>Test {i + 1}</b>
              <Reorder
                index={i}
                count={draft.tests.length}
                onMove={(by) => onChange(move(draft.tests, i, by))}
                onRemove={() => onChange(removeAt(draft.tests, i))}
                what="test"
              />
            </div>
            <Text
              label="The patient says"
              value={t.says}
              onChange={(says) => onChange(replaceAt(draft.tests, i, { ...t, says }))}
            />
            <div className="ed-grid">
              <Pick
                label="and the call"
                value={t.expect}
                options={EXPECTATIONS}
                onChange={(expect) => {
                  const { target: _dropped, ...rest } = t;
                  void _dropped;
                  onChange(replaceAt(draft.tests, i, { ...rest, expect }));
                }}
              />
              {(t.expect === 'flag_raised' || t.expect === 'field_captured') && (
                <Pick
                  label={t.expect === 'flag_raised' ? 'which flag' : 'which field'}
                  value={t.target ?? ''}
                  options={[
                    { value: '', label: 'Choose one' },
                    ...targets.map((x) => ({ value: x, label: x })),
                  ]}
                  onChange={(target) =>
                    onChange(
                      replaceAt(draft.tests, i, {
                        says: t.says,
                        expect: t.expect,
                        ...(target ? { target } : {}),
                      }),
                    )
                  }
                />
              )}
            </div>
          </div>
        );
      })}
      <button
        type="button"
        className="studio-btn ed-add"
        onClick={() => onChange([...draft.tests, { says: '', expect: 'call_ends' }])}
      >
        + Add a test
      </button>
    </Block>
  );
}

// ─── the sidebar ─────────────────────────────────────────────────────────────

type Tab = 'checks' | 'heard' | 'prompt';

function Side({
  errors,
  warnings,
  opening,
  heard,
  prompt,
}: {
  errors: StudioIssue[];
  warnings: StudioIssue[];
  opening: string | undefined;
  heard: string[];
  prompt: string | undefined;
}) {
  const [tab, setTab] = useState<Tab>('checks');
  const tabs: { id: Tab; label: string }[] = [
    { id: 'checks', label: `Checks (${errors.length + warnings.length})` },
    { id: 'heard', label: 'Patient hears' },
    { id: 'prompt', label: 'Prompt' },
  ];
  return (
    <>
      <div className="tabs" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={`tab ed-tab ${tab === t.id ? 'tab--on' : ''}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="ed-sidebody">
        {tab === 'checks' && (
          <>
            {errors.length === 0 && warnings.length === 0 && (
              <p className="ed-note">Nothing to report.</p>
            )}
            <Issues title="Must fix before publishing" issues={errors} bad />
            <Issues title="Worth a look" issues={warnings} />
          </>
        )}
        {tab === 'heard' && (
          <ol className="ed-heard">
            {heard.length === 0 && <li className="ed-note">Fix the draft to see the script.</li>}
            {opening && heard.length > 0 && <li>{opening}</li>}
            {heard.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ol>
        )}
        {tab === 'prompt' && (
          <pre className="ed-prompt">{prompt ?? 'Fix the draft to see the prompt.'}</pre>
        )}
      </div>
    </>
  );
}

function Issues({ title, issues, bad }: { title: string; issues: StudioIssue[]; bad?: boolean }) {
  if (issues.length === 0) return null;
  return (
    <div className="ed-issues">
      <span className="fld__l">{title}</span>
      <ul>
        {issues.map((issue, i) => (
          <li key={i} className={bad ? 'ed-issue ed-issue--bad' : 'ed-issue'}>
            <b>{issue.where}</b>
            {issue.message}
          </li>
        ))}
      </ul>
    </div>
  );
}
