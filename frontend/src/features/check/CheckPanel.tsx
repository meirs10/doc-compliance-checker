import { useState, type FormEvent } from "react";
import { api, errorMessage, type CheckRun } from "../../api";

type Props = {
  runs: CheckRun[];
  selectedId: string | null;
  usableRules: number;
  onSelect: (id: string) => void;
  onStarted: (run: CheckRun) => Promise<void>;
};

const STATUS_TEXT: Record<CheckRun["status"], string> = {
  queued: "Waiting",
  extracting: "Reading document",
  judging: "Checking rules",
  done: "Done",
  failed: "Failed",
};

/** Upload a document, start a check, and pick an earlier one. */
export function CheckPanel({ runs, selectedId, usableRules, onSelect, onStarted }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      await onStarted(await api.startRun(file));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h2>Check a document</h2>
      <form onSubmit={start}>
        <label htmlFor="document">Word document (.docx)</label>
        <input
          id="document"
          type="file"
          accept=".docx"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
        <button className="primary" disabled={busy || !file || usableRules === 0}>
          {busy ? "Uploading…" : `Check against ${usableRules} approved rule(s)`}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <ul className="runs">
        {runs.map((run) => (
          <li key={run.id}>
            <button aria-current={run.id === selectedId} onClick={() => onSelect(run.id)}>
              <span>{run.filename}</span>
              <span className="muted">
                {STATUS_TEXT[run.status]}
                {run.status === "judging" &&
                  run.steps_total > 0 &&
                  ` ${run.steps_done}/${run.steps_total}`}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
