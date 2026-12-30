import { useEffect, useState } from "react";
import { api, errorMessage, type CheckRun, type ParsedDocument, type RuleResult } from "../../api";
import { DocumentView, type Focus } from "./DocumentView";

const OUTCOME_TEXT: Record<RuleResult["outcome"], string> = {
  violated: "Violated",
  needs_review: "Needs review",
  not_checked: "Not checked",
  passed: "Passed",
};
const OUTCOMES = Object.keys(OUTCOME_TEXT) as RuleResult["outcome"][];

/** One result per rule, next to the document with every finding highlighted. */
export function Report({ run }: { run: CheckRun }) {
  const [document, setDocument] = useState<ParsedDocument | null>(null);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [error, setError] = useState<string | null>(null);

  const done = run.status === "done";
  useEffect(() => {
    if (done) api.getDocument(run.id).then(setDocument, (e) => setError(errorMessage(e)));
  }, [done, run.id]);

  if (run.status === "failed") {
    return (
      <section>
        <h2>{run.filename}</h2>
        <p className="error">This check failed: {run.error}</p>
      </section>
    );
  }
  if (!run.judgment) {
    return (
      <section>
        <h2>{run.filename}</h2>
        <progress
          aria-label="Check progress"
          value={run.steps_total ? run.steps_done : undefined}
          max={run.steps_total || undefined}
        />
      </section>
    );
  }

  const { results, path } = run.judgment;
  const findings = results.flatMap((result) => result.findings);
  const ruleText = new Map(run.rules.map((rule) => [rule.id, rule.text]));

  return (
    <section>
      <h2>{run.filename}</h2>
      <div className="summary">
        {OUTCOMES.map((outcome) => (
          <span key={outcome} className={`tag ${outcome}`}>
            {OUTCOME_TEXT[outcome]}: {results.filter((r) => r.outcome === outcome).length}
          </span>
        ))}
        <span className="muted">
          {path === "direct" ? "Whole document read at once" : "Read in chunks"}
        </span>
      </div>
      {run.placeholders.length > 0 && (
        <p className="banner needs_review">Sample result from: {run.placeholders.join(", ")}</p>
      )}
      {error && <p className="error">{error}</p>}
      {document && document.warnings.length > 0 && (
        <div className="banner not_checked">
          <strong>Parts of the file were not checked</strong>
          <ul>
            {document.warnings.map((warning) => (
              <li key={`${warning.section_path.join()}${warning.message}`}>{warning.message}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="report">
        <ul className="cards">
          {results.map((result) => (
            <li key={result.rule_id}>
              <div className="row">
                <strong>{ruleText.get(result.rule_id)}</strong>
                <span className={`tag ${result.outcome}`}>{OUTCOME_TEXT[result.outcome]}</span>
              </div>
              {result.not_checked_reason && (
                <p className="muted">Not fully checked: {result.not_checked_reason}</p>
              )}
              {result.findings.map((finding) => (
                <div key={finding.id} className={`finding ${finding.status}`}>
                  {finding.quote && <blockquote>{finding.quote}</blockquote>}
                  <p>{finding.explanation}</p>
                  {finding.block_id && (
                    <button onClick={() => setFocus({ blockId: finding.block_id! })}>
                      Show in document
                    </button>
                  )}
                </div>
              ))}
            </li>
          ))}
        </ul>
        {document && (
          <DocumentView
            runId={run.id}
            document={document}
            findings={findings}
            focus={focus}
          />
        )}
      </div>
    </section>
  );
}
