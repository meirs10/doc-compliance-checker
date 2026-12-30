import { useState, type FormEvent } from "react";
import { api, errorMessage, type Rule } from "../../api";
import { WordingEditor } from "./WordingEditor";

type Props = { rules: Rule[]; onChange: () => Promise<void> };

/** Type rules, get a clearer wording suggested for each, then choose the final wording. */
export function RulesPanel({ rules, onChange }: Props) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      // Refresh even after a failure: rules are saved before the suggestions are made.
      await onChange().catch((e) => setError(errorMessage(e)));
      setBusy(false);
    }
  }

  function addRules(event: FormEvent) {
    event.preventDefault();
    const lines = text
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    void run(async () => {
      for (const [index, line] of lines.entries()) {
        await api.createRule(line);
        // Keep only what is not saved yet, so a retry adds nothing twice.
        setText(lines.slice(index + 1).join("\n"));
      }
      await api.refineRules();
    });
  }

  return (
    <section>
      <h2>Rules</h2>
      <form onSubmit={addRules}>
        <label htmlFor="new-rules">New rules, one per line</label>
        <textarea
          id="new-rules"
          rows={4}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={"no customer names pls\nmust have a version history"}
        />
        <button className="primary" disabled={busy || !text.trim()}>
          {busy ? "Working…" : "Add and suggest wording"}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {rules.some((rule) => !rule.guide) && (
        <button disabled={busy} onClick={() => run(api.refineRules)}>
          Suggest wording for rules without one
        </button>
      )}
      <ul className="cards">
        {rules.map((rule) => (
          <li key={rule.id}>
            <div className="row">
              <strong>{rule.approved ? rule.guide?.interpretation : rule.text}</strong>
              <span className={`tag ${rule.approved ? "passed" : "needs_review"}`}>
                {rule.approved ? "Approved" : "Needs approval"}
              </span>
            </div>
            {rule.approved && rule.guide?.interpretation !== rule.text && (
              <p className="muted">You wrote: {rule.text}</p>
            )}
            <WordingEditor
              key={rule.guide?.interpretation}
              rule={rule}
              busy={busy}
              onApprove={(wording) => run(() => api.approveRule(rule.id, wording))}
            />
            <div className="row">
              <label className="inline">
                <input
                  type="checkbox"
                  checked={rule.enabled}
                  disabled={busy}
                  onChange={(e) => run(() => api.setRuleEnabled(rule.id, e.target.checked))}
                />
                Use in checks
              </label>
              <button disabled={busy} onClick={() => run(() => api.deleteRule(rule.id))}>
                Delete
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
