import type {
  Capture,
  DraftQuestionFlag,
  DraftRedFlag,
  RedFlagAction,
} from '@metafora/contracts';
import { Area, Lines, Pick, Reorder, Text } from './fields.tsx';

/**
 * The two kinds of flag, and the one thing they share: what it asks of a human.
 *
 * The levels are graded by what they *ask of a person*, not by how serious the
 * words sounded -- which is why the labels below say what happens next.
 */

export const ACTIONS: { value: RedFlagAction; label: string }[] = [
  { value: 'note_only', label: 'Note it (nobody is asked to do anything)' },
  { value: 'soft_review', label: 'The unit looks at it' },
  { value: 'urgent_escalate', label: 'A clinician owes a decision (the call carries on)' },
  { value: 'end_call', label: 'Stop the call and say something' },
];

/** The sentence a patient hears when a flag stops the call: only then. */
function Say({
  action,
  value,
  onChange,
}: {
  action: RedFlagAction;
  value: string | undefined;
  onChange: (value: string | undefined) => void;
}) {
  if (action !== 'end_call') return null;
  return (
    <Area
      label="What the patient hears as the call stops"
      rows={3}
      value={value ?? ''}
      onChange={(v) => onChange(v || undefined)}
      hint="Spoken word for word, in place of anything the assistant would have said. Say what happens next."
    />
  );
}

/** A flag that hangs off one question's answer. */
export function QuestionFlagEditor({
  flag,
  capture,
  onChange,
  index,
  count,
  onMove,
  onRemove,
}: {
  flag: DraftQuestionFlag;
  capture: Capture;
  onChange: (flag: DraftQuestionFlag) => void;
  index: number;
  count: number;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}) {
  const values = capture.type === 'enum' ? capture.values : [];
  return (
    <div className="ed-card ed-card--flag">
      <div className="ed-card__h">
        <b>{flag.label || 'Untitled flag'}</b>
        <Reorder index={index} count={count} onMove={onMove} onRemove={onRemove} what="flag" />
      </div>
      <div className="ed-grid">
        <Text
          label="What the clinician reads"
          value={flag.label}
          onChange={(label) => onChange({ ...flag, label })}
          placeholder="Patient cannot attend"
        />
        <Pick
          label="What it asks of a person"
          value={flag.action}
          options={ACTIONS}
          onChange={(action) =>
            onChange({ ...flag, action, ...(action === 'end_call' ? {} : { say: undefined }) })
          }
        />
      </div>
      {values.length > 0 && (
        <Pick
          label="Raise it when the answer is exactly"
          value={flag.whenValue ?? ''}
          options={[
            { value: '', label: 'Not by an exact answer' },
            ...values.map((v) => ({ value: v, label: v })),
          ]}
          onChange={(v) => onChange({ ...flag, whenValue: v || undefined })}
          hint="A table lookup: no model, no phrasing to get wrong. Prefer this wherever the choices can say it."
        />
      )}
      <Area
        label={values.length > 0 ? 'Or when, in words (judged by the assistant)' : 'Raise it when (judged by the assistant)'}
        value={flag.when ?? ''}
        onChange={(v) => onChange({ ...flag, when: v || undefined })}
        hint={
          values.length > 0
            ? 'For what the choices cannot say: a hedge that is really a refusal. Leave empty if the exact answer is enough.'
            : 'A free-text answer can only be judged, so describe the situation. Do not quote the words a red flag listens for.'
        }
      />
      <Say action={flag.action} value={flag.say} onChange={(say) => onChange({ ...flag, say })} />
      <Text
        label="An answer that should raise it"
        value={flag.provingAnswer}
        onChange={(provingAnswer) => onChange({ ...flag, provingAnswer })}
        hint="Kept with the protocol as the example of what this flag is for."
      />
    </div>
  );
}

/** A flag the gate runs on every turn, before the assistant says anything. */
export function RedFlagEditor({
  flag,
  onChange,
  index,
  count,
  onMove,
  onRemove,
}: {
  flag: DraftRedFlag;
  onChange: (flag: DraftRedFlag) => void;
  index: number;
  count: number;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}) {
  return (
    <div className="ed-card ed-card--flag">
      <div className="ed-card__h">
        <b>{flag.label || 'Untitled red flag'}</b>
        <Reorder index={index} count={count} onMove={onMove} onRemove={onRemove} what="red flag" />
      </div>
      <div className="ed-grid">
        <Text
          label="What the clinician reads"
          value={flag.label}
          onChange={(label) => onChange({ ...flag, label })}
          placeholder="New or worsening pain at the operation site"
        />
        <Pick
          label="What it asks of a person"
          value={flag.action}
          options={ACTIONS}
          onChange={(action) =>
            onChange({ ...flag, action, ...(action === 'end_call' ? {} : { say: undefined }) })
          }
        />
      </div>
      <Lines
        label="Phrases to listen for, one per line"
        value={flag.patterns}
        onChange={(patterns) => onChange({ ...flag, patterns })}
        rows={4}
        placeholder={'new pain\nred and hot'}
      />
      <Say action={flag.action} value={flag.say} onChange={(say) => onChange({ ...flag, say })} />
      <Text
        label="Something a patient might say that must trip it"
        value={flag.provingUtterance}
        onChange={(provingUtterance) => onChange({ ...flag, provingUtterance })}
        hint="Checked for real when you publish: it has to contain one of the phrases above."
      />
    </div>
  );
}

/** Why a red flag's phrases need care, in the author's language. Beside the
 *  editor and not behind a tooltip, because it is the rule most likely to be
 *  learned the hard way. */
export function FalsePositives() {
  return (
    <div className="note">
      <b>This listens for words, and cannot tell what they mean.</b>
      It does not understand &ldquo;no&rdquo;: a flag listening for <i>new pain</i> fires on
      &ldquo;no new pain at all&rdquo;. So a red flag is only a good idea when the right response to
      a false alarm is still acceptable — someone ringing a patient who did not need it is;
      anything that sounds like advice is not. Prefer phrases of two or more words, never a word
      like <i>pain</i> on its own, and give a question&rsquo;s answer a flag of its own where the
      question supplies the meaning.
    </div>
  );
}
