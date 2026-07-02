import { useMemo } from "react";
import type { RankingRow } from "../types";

function flattenRow(raw: Record<string, unknown>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(raw)) {
    if (value === null || value === undefined) {
      out[key] = "";
    } else if (typeof value === "object" && !Array.isArray(value)) {
      for (const [subKey, subVal] of Object.entries(value as Record<string, unknown>)) {
        if (subVal !== null && typeof subVal === "object") continue; // skip going deeper than 1 level
        out[`${key}.${subKey}`] = String(subVal ?? "");
      }
    } else if (Array.isArray(value)) {
      out[key] = value.length ? `${value.length} item(s)` : "";
    } else {
      out[key] = String(value);
    }
  }
  return out;
}

/** Score badge with a thin fill bar underneath — reads as a mini progress
 * indicator rather than a bare number, which is what made the old version
 * feel more like raw data output than a polished product. */
function ScoreBadge({ score }: { score: number }) {
  const tone =
    score >= 80
      ? { pill: "bg-signal/10 text-signal", bar: "bg-signal" }
      : score >= 60
      ? { pill: "bg-accent-soft text-accent", bar: "bg-accent" }
      : { pill: "bg-ink/5 text-ink/50", bar: "bg-ink/30" };
  return (
    <div className="inline-flex w-16 flex-col gap-1">
      <span className={`inline-flex items-center justify-center rounded-full px-2.5 py-1 font-mono text-xs font-medium ${tone.pill}`}>
        {score.toFixed(1)}
      </span>
      <div className="h-1 w-full overflow-hidden rounded-full bg-ink/[0.06]">
        <div className={`h-full rounded-full ${tone.bar}`} style={{ width: `${Math.min(100, Math.max(0, score))}%` }} />
      </div>
    </div>
  );
}

/** Top 3 get a subtle medal marker instead of a plain integer — a small
 * detail that reads as "designed" rather than "default table styling." */
function RankMarker({ rank }: { rank: number }) {
  const medal = rank === 1 ? "🥇" : rank === 2 ? "🥈" : rank === 3 ? "🥉" : null;
  return (
    <span className="inline-flex items-center gap-1.5 font-mono text-ink/60">
      {medal && <span className="text-sm leading-none">{medal}</span>}
      {rank}
    </span>
  );
}

interface Props {
  rows: RankingRow[];
  /**
   * Optional preferred column order — these render first (left-most) if
   * present in the data. Any other field found in raw_data that isn't in
   * this list is still shown, appended after. Pass [] or omit to just show
   * every discovered field alphabetically.
   */
  extraColumns?: string[];
}

export default function ResultsTable({ rows, extraColumns = [] }: Props) {
  const flatRows = useMemo(() => rows.map((r) => ({ meta: r, flat: flattenRow(r.raw_data) })), [rows]);

  // Union of every field key present across the current page's rows, so we
  // never silently drop a field just because it wasn't in a hardcoded list.
  const columns = useMemo(() => {
    const discovered = new Set<string>();
    flatRows.forEach(({ flat }) => Object.keys(flat).forEach((k) => discovered.add(k)));
    const discoveredSorted = Array.from(discovered).sort();
    const prioritized = extraColumns.filter((c) => discovered.has(c));
    const rest = discoveredSorted.filter((c) => !prioritized.includes(c));
    return [...prioritized, ...rest];
  }, [flatRows, extraColumns]);

  if (rows.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-line py-16 text-center text-sm text-ink/40">
        No ranked candidates yet.
      </div>
    );
  }

  const headerCell =
    "whitespace-nowrap px-4 py-3 font-mono text-[11px] font-semibold uppercase tracking-wider text-ink/45";
  const stickyHeaderCell = `sticky top-0 z-20 bg-paper ${headerCell}`;

  return (
    <div className="overflow-hidden rounded-xl border border-line bg-white shadow-sm">
      {/* Bounded height + overflow-y-auto gives a real sticky header (top-0
          only pins within a scrolling ancestor, and the page body itself
          scrolls past a taller table otherwise). 640px comfortably shows
          ~10 rows before needing to scroll, matching the page size. */}
      <div className="max-h-[640px] overflow-auto">
        <table className="min-w-full border-separate border-spacing-0 text-left text-sm">
          <thead>
            <tr>
              <th className={`sticky left-0 z-30 w-16 border-b border-line bg-paper ${stickyHeaderCell}`}>Rank</th>
              <th className={`sticky left-16 z-30 w-36 border-b border-line bg-paper ${stickyHeaderCell}`}>
                Candidate ID
              </th>
              <th className={`sticky left-[13rem] z-30 w-24 border-b border-line bg-paper shadow-[2px_0_4px_-2px_rgba(15,23,42,0.08)] ${stickyHeaderCell}`}>
                Score
              </th>
              {columns.map((c) => (
                <th key={c} className={`min-w-[160px] border-b border-line ${stickyHeaderCell}`}>
                  {c}
                </th>
              ))}
              <th className={`min-w-[280px] border-b border-line ${stickyHeaderCell}`}>Reasoning</th>
            </tr>
          </thead>
          <tbody>
            {flatRows.map(({ meta, flat }, i) => {
              const zebra = i % 2 === 1 ? "bg-ink/[0.012]" : "bg-white";
              const rowBg = meta.is_honeypot_suspect ? "bg-red-50/50" : zebra;
              return (
                <tr key={meta.candidate_id} className={`group ${rowBg} transition-colors hover:bg-accent-soft/40`}>
                  <td className={`sticky left-0 z-10 border-b border-line/60 bg-inherit px-4 py-3 align-top group-hover:bg-accent-soft/40`}>
                    <RankMarker rank={meta.rank} />
                  </td>
                  <td className="sticky left-16 z-10 border-b border-line/60 bg-inherit px-4 py-3 align-top font-mono text-ink/80 group-hover:bg-accent-soft/40">
                    {meta.candidate_id}
                  </td>
                  <td className="sticky left-[13rem] z-10 border-b border-line/60 bg-inherit px-4 py-3 align-top shadow-[2px_0_4px_-2px_rgba(15,23,42,0.06)] group-hover:bg-accent-soft/40">
                    <ScoreBadge score={meta.final_score} />
                  </td>
                  {columns.map((c) => (
                    <td
                      key={c}
                      className="max-w-[240px] truncate border-b border-line/60 px-4 py-3 align-top text-ink/70"
                      title={flat[c] || undefined}
                    >
                      {flat[c] || <span className="text-ink/20">—</span>}
                    </td>
                  ))}
                  <td className="max-w-[320px] border-b border-line/60 px-4 py-3 align-top text-ink/60">
                    <p className="line-clamp-3">{meta.reasoning}</p>
                    {meta.is_honeypot_suspect && (
                      <span className="mt-1 inline-block rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-medium text-red-700">
                        flagged
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}