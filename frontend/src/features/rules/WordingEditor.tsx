import { useState } from "react";
import type { Rule } from "../../api";

type Props = { rule: Rule; busy: boolean; onApprove: (wording: string) => void };

/** Accept the suggested wording, change it, or decline it and keep your own. */
export function WordingEditor({ rule, busy, onApprove }: Props) {
  const saved = rule.guide?.interpretation ?? rule.text;
  const [text, setText] = useState(saved);
  const wording = text.trim();

  return (
    <details open={!rule.approved}>
      <summary>
        {rule.approved ? "Change the wording" : rule.guide ? "Suggested wording" : "Your wording"}
      </summary>
      <textarea
        aria-label="Wording"
        rows={2}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {(!rule.approved || wording !== saved) && (
        <button
          className="primary"
          disabled={busy || !wording}
          onClick={() => onApprove(wording)}
        >
          {rule.approved ? "Save change" : "Use this wording"}
        </button>
      )}{" "}
      {!rule.approved && saved !== rule.text && (
        <button disabled={busy} onClick={() => onApprove(rule.text)}>
          Keep mine
        </button>
      )}
    </details>
  );
}
