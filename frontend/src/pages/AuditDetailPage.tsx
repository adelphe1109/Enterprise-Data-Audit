import { useState } from "react";
import { useParams, Link } from "react-router-dom";
import { useAudit, useAnomalies, downloadAuditReport } from "../api/hooks";

export default function AuditDetailPage() {
  const { id } = useParams<{ id: string }>();
  if (!id) return null;

  const audit = useAudit(id);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [dlError, setDlError] = useState<string | null>(null);

  if (audit.isLoading) return <p className="text-slate-500">Loading…</p>;
  if (!audit.data) return <p className="text-red-600">Audit not found.</p>;
  const a = audit.data;

  async function onDownload() {
    setDlError(null);
    setDownloading(true);
    try {
      await downloadAuditReport(a.id);
    } catch (e) {
      setDlError(e instanceof Error ? e.message : "Download failed");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <Link
          to={`/datasets/${a.dataset_id}`}
          className="text-sm text-blue-600 hover:underline"
        >
          ← Back to dataset
        </Link>
        <div className="flex items-start justify-between mt-2">
          <div>
            <h2 className="text-xl font-semibold">Audit {a.id.slice(0, 8)}</h2>
            <p className="text-sm text-slate-500">
              {new Date(a.created_at).toLocaleString()} · status{" "}
              <span className="font-medium">{a.status}</span>
            </p>
          </div>
          <button
            onClick={onDownload}
            disabled={downloading}
            className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm disabled:opacity-50"
          >
            {downloading ? "Generating…" : "Download PDF report"}
          </button>
        </div>
        {dlError && <div className="mt-2 text-sm text-red-600">{dlError}</div>}
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Box
          label="Global score"
          value={a.global_score != null ? a.global_score.toFixed(1) : "N/A"}
        />
        <Box
          label="Coverage"
          value={
            a.coverage_rate != null
              ? `${(a.coverage_rate * 100).toFixed(0)}%`
              : "N/A"
          }
        />
        <Box label="Passed" value={a.passed_rules ?? 0} accent="good" />
        <Box label="Failed" value={a.failed_rules ?? 0} accent="bad" />
      </div>

      <section>
        <h3 className="text-lg font-medium mb-3">Results</h3>
        <div className="border rounded bg-white overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
              <tr>
                <th className="text-left px-4 py-2">Status</th>
                <th className="text-left px-4 py-2">Checked</th>
                <th className="text-right px-4 py-2">Failed</th>
                <th className="text-right px-4 py-2">Rate</th>
                <th className="text-right px-4 py-2">Anomalies</th>
                <th className="text-right px-4 py-2"></th>
              </tr>
            </thead>
            <tbody>
              {a.results.map((r: any) => (
                <ResultRow
                  key={r.id}
                  result={r}
                  expanded={expanded === r.id}
                  onToggle={() => setExpanded(expanded === r.id ? null : r.id)}
                />
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function ResultRow({
  result,
  expanded,
  onToggle,
}: {
  result: any;
  expanded: boolean;
  onToggle: () => void;
}) {
  const statusColors: Record<string, string> = {
    passed: "text-emerald-600",
    failed: "text-red-600",
    error: "text-amber-600",
    skipped: "text-slate-500",
  };
  const hasAnomalies = result.rows_failed > 0 && result.status === "failed";

  return (
    <>
      <tr className="border-t">
        <td
          className={`px-4 py-2 font-medium ${statusColors[result.status] ?? ""}`}
        >
          {result.status}
        </td>
        <td className="px-4 py-2">{result.rows_checked}</td>
        <td className="px-4 py-2 text-right">{result.rows_failed}</td>
        <td className="px-4 py-2 text-right">
          {(result.failure_rate * 100).toFixed(1)}%
        </td>
        <td className="px-4 py-2 text-right">
          {result.anomaly_count}
          {result.anomalies_truncated && (
            <span className="text-xs text-slate-400"> (truncated)</span>
          )}
        </td>
        <td className="px-4 py-2 text-right">
          {hasAnomalies && (
            <button
              className="text-blue-600 hover:underline text-xs"
              onClick={onToggle}
            >
              {expanded ? "Hide" : "Show"}
            </button>
          )}
        </td>
      </tr>
      {expanded && hasAnomalies && (
        <tr>
          <td colSpan={6} className="bg-slate-50 p-4">
            <AnomaliesPanel resultId={result.id} />
          </td>
        </tr>
      )}
      {result.status === "error" && result.error_message && (
        <tr>
          <td
            colSpan={6}
            className="bg-amber-50 text-amber-700 text-xs px-4 py-2"
          >
            Error: {result.error_message}
          </td>
        </tr>
      )}
    </>
  );
}

function AnomaliesPanel({ resultId }: { resultId: string }) {
  const [page, setPage] = useState(1);
  const anomalies = useAnomalies(resultId, page, 25);

  if (anomalies.isLoading)
    return <p className="text-xs text-slate-500">Loading…</p>;
  if (!anomalies.data)
    return <p className="text-xs text-red-600">Failed to load.</p>;

  const { items, total, page_size } = anomalies.data;
  const total_pages = Math.max(1, Math.ceil(total / page_size));

  return (
    <div>
      <table className="w-full text-xs">
        <thead className="text-slate-500 uppercase">
          <tr>
            <th className="text-left py-1">Row</th>
            <th className="text-left py-1">Column</th>
            <th className="text-left py-1">Detected</th>
            <th className="text-left py-1">Expected</th>
            <th className="text-left py-1">Message</th>
          </tr>
        </thead>
        <tbody>
          {items.map((a: any) => (
            <tr key={a.id} className="border-t">
              <td className="py-1 font-mono">{a.row_index}</td>
              <td className="py-1">{a.column_name ?? "—"}</td>
              <td className="py-1 font-mono text-red-700">
                {a.detected_value ?? "∅"}
              </td>
              <td className="py-1 text-slate-500">{a.expected_value ?? ""}</td>
              <td className="py-1 text-slate-700">{a.message}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {total_pages > 1 && (
        <div className="flex items-center gap-2 mt-2 text-xs">
          <button
            onClick={() => setPage(page - 1)}
            disabled={page <= 1}
            className="px-2 py-1 border rounded disabled:opacity-50"
          >
            ← Prev
          </button>
          <span className="text-slate-500">
            Page {page} / {total_pages} ({total} anomalies)
          </span>
          <button
            onClick={() => setPage(page + 1)}
            disabled={page >= total_pages}
            className="px-2 py-1 border rounded disabled:opacity-50"
          >
            Next →
          </button>
        </div>
      )}
    </div>
  );
}

function Box({
  label,
  value,
  accent = "neutral",
}: {
  label: string;
  value: string | number;
  accent?: "neutral" | "good" | "bad";
}) {
  const color = {
    neutral: "text-slate-900",
    good: "text-emerald-600",
    bad: "text-red-600",
  }[accent];
  return (
    <div className="border rounded bg-white p-3">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-xl font-semibold ${color}`}>{value}</div>
    </div>
  );
}
