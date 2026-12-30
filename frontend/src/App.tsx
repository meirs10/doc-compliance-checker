import { useCallback, useEffect, useState } from "react";
import { api, errorMessage, type AppStatus, type CheckRun, type Rule } from "./api";
import { CheckPanel } from "./features/check/CheckPanel";
import { Report } from "./features/report/Report";
import { RulesPanel } from "./features/rules/RulesPanel";

const POLL_MS = 1000;

const isActive = (run: CheckRun | null) => run !== null && !["done", "failed"].includes(run.status);

export function App() {
  const [status, setStatus] = useState<AppStatus | null>(null);
  const [rules, setRules] = useState<Rule[]>([]);
  const [runs, setRuns] = useState<CheckRun[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadRules = useCallback(async () => setRules(await api.listRules()), []);
  const loadRuns = useCallback(async () => setRuns(await api.listRuns()), []);

  useEffect(() => {
    Promise.all([api.status().then(setStatus), loadRules(), loadRuns()]).catch((e) =>
      setError(errorMessage(e)),
    );
  }, [loadRules, loadRuns]);

  // Refresh once a second while any check is still running.
  const anyActive = runs.some(isActive);
  useEffect(() => {
    if (!anyActive) return;
    const timer = setInterval(() => loadRuns().catch((e) => setError(errorMessage(e))), POLL_MS);
    return () => clearInterval(timer);
  }, [anyActive, loadRuns]);

  const selected = runs.find((run) => run.id === selectedId) ?? null;
  const usableRules = rules.filter((rule) => rule.approved && rule.enabled).length;

  return (
    <>
      <header>
        <h1>Doc Compliance Checker</h1>
        {status && !status.llm_configured && (
          <span className="tag needs_review">No API key: set OPENROUTER_API_KEY in .env</span>
        )}
      </header>
      {error && (
        <p className="banner violated" role="alert">
          {error}
        </p>
      )}
      {status && status.placeholders.length > 0 && (
        <p className="banner needs_review">
          Sample data: {status.placeholders.join(", ")} not built yet. Results are not real checks.
        </p>
      )}
      <main>
        <aside>
          <RulesPanel rules={rules} onChange={loadRules} />
          <CheckPanel
            runs={runs}
            selectedId={selectedId}
            usableRules={usableRules}
            onSelect={setSelectedId}
            onStarted={async (run) => {
              await loadRuns();
              setSelectedId(run.id);
            }}
          />
        </aside>
        {selected ? (
          <Report key={selected.id} run={selected} />
        ) : (
          <section className="empty">Add a rule, approve it, then check a document.</section>
        )}
      </main>
    </>
  );
}
