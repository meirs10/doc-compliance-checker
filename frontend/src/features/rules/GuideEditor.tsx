import { useId, useState } from "react";
import type { RuleGuide } from "../../api";

type Props = {
  guide: RuleGuide;
  approved: boolean;
  busy: boolean;
  onApprove: (guide: RuleGuide) => void;
};

const toLines = (items: string[]) => items.join("\n");
const fromLines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

/** Edit the drafted guide. Nothing is used in a check until it is approved. */
export function GuideEditor({ guide, approved, busy, onApprove }: Props) {
  const id = useId();
  const [interpretation, setInterpretation] = useState(guide.interpretation);
  const [scope, setScope] = useState(guide.scope);
  const [counts, setCounts] = useState(toLines(guide.counts));
  const [doesNotCount, setDoesNotCount] = useState(toLines(guide.does_not_count));

  const edited: RuleGuide = {
    ...guide,
    interpretation: interpretation.trim(),
    scope,
    counts: fromLines(counts),
    does_not_count: fromLines(doesNotCount),
  };
  const changed = JSON.stringify(edited) !== JSON.stringify(guide);

  return (
    <details open={!approved}>
      <summary>How this rule is applied</summary>
      <label htmlFor={`${id}-interpretation`}>Meaning</label>
      <textarea
        id={`${id}-interpretation`}
        rows={3}
        value={interpretation}
        onChange={(e) => setInterpretation(e.target.value)}
      />
      <label htmlFor={`${id}-scope`}>Judged on</label>
      <select
        id={`${id}-scope`}
        value={scope}
        onChange={(e) => setScope(e.target.value as RuleGuide["scope"])}
      >
        <option value="passage">Each passage</option>
        <option value="document">The whole document</option>
      </select>
      <label htmlFor={`${id}-counts`}>Counts as a violation (one per line)</label>
      <textarea
        id={`${id}-counts`}
        rows={3}
        value={counts}
        onChange={(e) => setCounts(e.target.value)}
      />
      <label htmlFor={`${id}-not`}>Does not count (one per line)</label>
      <textarea
        id={`${id}-not`}
        rows={3}
        value={doesNotCount}
        onChange={(e) => setDoesNotCount(e.target.value)}
      />
      {guide.tricky_examples.length > 0 && (
        <>
          <p className="label">Tricky examples</p>
          <ul className="examples">
            {guide.tricky_examples.map((example) => (
              <li key={example.text}>
                “{example.text}” {example.violates ? "Violates" : "Allowed"}: {example.why}
              </li>
            ))}
          </ul>
        </>
      )}
      {(!approved || changed) && (
        <button
          className="primary"
          disabled={busy || !edited.interpretation}
          onClick={() => onApprove(edited)}
        >
          {approved ? "Approve changes" : "Approve rule"}
        </button>
      )}
    </details>
  );
}
