import { useState, type FormEvent } from "react";
import { api, errorMessage, type Rule } from "../../api";
import { GuideEditor } from "./GuideEditor";

type Props = { rules: Rule[]; onChange: () => Promise<void> };

/** Write a rule, let the smart LLM draft its guide, then edit and approve it. */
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
      // Refresh even after a failure: a rule may be saved before drafting fails.
      await onChange().catch((e) => setError(errorMessage(e)));
      setBusy(false);
    }
  }

  function addRule(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const rule = await api.createRule(text);
      setText("");
      await api.refineRule(rule.id);
    });
  }

  return (
    <section>
      <h2>Rules</h2>
      <form onSubmit={addRule}>
        <label htmlFor="new-rule">New rule</label>
        <textarea
          id="new-rule"
          rows={2}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="The document must not reveal numeric performance figures."
        />
        <button className="primary" disabled={busy || !text.trim()}>
          {busy ? "Working…" : "Add and draft guide"}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <ul className="cards">
        {rules.map((rule) => (
          <li key={rule.id}>
            <div className="row">
              <strong>{rule.text}</strong>
              <span className={`tag ${rule.approved ? "passed" : "needs_review"}`}>
                {rule.approved ? "Approved" : "Needs approval"}
              </span>
            </div>
            {rule.guide && (
              <GuideEditor
                key={JSON.stringify(rule.guide)}
                guide={rule.guide}
                approved={rule.approved}
                busy={busy}
                onApprove={(guide) => run(() => api.approveRule(rule.id, guide))}
              />
            )}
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
              <span>
                <button disabled={busy} onClick={() => run(() => api.refineRule(rule.id))}>
                  Redraft
                </button>{" "}
                <button disabled={busy} onClick={() => run(() => api.deleteRule(rule.id))}>
                  Delete
                </button>
              </span>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
