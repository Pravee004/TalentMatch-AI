import { useState } from "react";
import type { ExportFormat } from "../types";

interface Props {
  defaultCount?: number;
  onClose: () => void;
  onExport: (format: ExportFormat, count: number) => Promise<void>;
}

export default function ExportModal({ defaultCount = 100, onClose, onExport }: Props) {
  const [format, setFormat] = useState<ExportFormat>("csv");
  const [count, setCount] = useState(defaultCount);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handleExport() {
    setBusy(true);
    setError("");
    try {
      await onExport(format, count);
      onClose();
    } catch (e) {
      setError("Export failed — check that ranking has been run for this job.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/30 px-4">
      <div className="w-full max-w-sm rounded-xl border border-line bg-white p-6 shadow-xl">
        <h3 className="font-display text-base font-semibold">Export results</h3>
        <p className="mt-1 text-sm text-ink/50">Choose a format and how many ranked candidates to include.</p>

        <label className="mt-5 block text-xs font-medium uppercase tracking-wide text-ink/50">
          Export format
        </label>
        <select
          className="focus-ring mt-1.5 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm"
          value={format}
          onChange={(e) => setFormat(e.target.value as ExportFormat)}
        >
          <option value="csv">CSV</option>
          <option value="pdf">PDF</option>
          <option value="docx">DOCX</option>
        </select>

        <label className="mt-4 block text-xs font-medium uppercase tracking-wide text-ink/50">
          Number of candidates
        </label>
        <input
          type="number"
          min={1}
          max={100}
          className="focus-ring mt-1.5 w-full rounded-lg border border-line bg-white px-3 py-2 text-sm"
          value={count}
          onChange={(e) => setCount(Number(e.target.value))}
        />

        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}

        <div className="mt-6 flex justify-end gap-2">
          <button
            className="focus-ring rounded-lg px-4 py-2 text-sm font-medium text-ink/60 hover:bg-ink/5"
            onClick={onClose}
            disabled={busy}
          >
            Cancel
          </button>
          <button
            className="focus-ring rounded-lg bg-ink px-4 py-2 text-sm font-medium text-white hover:bg-ink/90 disabled:opacity-50"
            onClick={handleExport}
            disabled={busy}
          >
            {busy ? "Exporting…" : "Export"}
          </button>
        </div>
      </div>
    </div>
  );
}
