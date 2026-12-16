import { Link } from "react-router-dom";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";
import { useOverview, useRanking } from "../api/hooks";

export default function DashboardPage() {
  const overview = useOverview();
  const ranking = useRanking(10);

  if (overview.isLoading) return <p className="text-slate-500">Loading…</p>;
  if (!overview.data) return <p className="text-red-600">Failed to load.</p>;
  const o = overview.data;

  const dimChart = Object.entries(o.by_dimension).map(([dim, v]) => ({
    dimension: dim.replace("_", " "),
    score: v.score ?? 0,
  }));

  return (
    <div className="space-y-10">
      <div>
        <h2 className="text-xl font-semibold mb-4">Dashboard</h2>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <KPI
            label="Global score"
            value={
              o.global_score != null
                ? `${o.global_score.toFixed(1)} / 100`
                : "N/A"
            }
            sub={
              o.coverage_rate != null
                ? `coverage ${(o.coverage_rate * 100).toFixed(0)}%`
                : undefined
            }
            accent={
              o.global_score == null
                ? "neutral"
                : o.global_score >= 80
                  ? "good"
                  : o.global_score >= 60
                    ? "warn"
                    : "bad"
            }
          />
          <KPI
            label="Datasets audited"
            value={`${o.datasets_with_audit} / ${o.total_datasets}`}
          />
          <KPI
            label="Rules executed"
            value={o.passed_rules + o.failed_rules}
            sub={`${o.total_rules} total`}
          />
          <KPI label="Anomalies detected" value={o.total_anomalies_detected} />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section>
          <h3 className="text-lg font-medium mb-3">Score by dimension</h3>
          {dimChart.length > 0 ? (
            <div className="border rounded bg-white p-4 h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={dimChart}
                  layout="vertical"
                  margin={{ left: 100 }}
                >
                  <XAxis type="number" domain={[0, 100]} />
                  <YAxis
                    type="category"
                    dataKey="dimension"
                    width={100}
                    tick={{ fontSize: 12 }}
                  />
                  <Tooltip />
                  <Bar dataKey="score">
                    {dimChart.map((entry) => (
                      <Cell
                        key={entry.dimension}
                        fill={
                          entry.score >= 80
                            ? "#10b981"
                            : entry.score >= 60
                              ? "#f59e0b"
                              : "#ef4444"
                        }
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="text-slate-500 text-sm">No dimension data yet.</p>
          )}
        </section>

        <section>
          <h3 className="text-lg font-medium mb-3">Anomalies by severity</h3>
          {Object.keys(o.anomalies_by_severity).length > 0 ? (
            <div className="border rounded bg-white p-4">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-xs text-slate-500 uppercase">
                    <th className="text-left py-2">Severity</th>
                    <th className="text-right py-2">Count</th>
                  </tr>
                </thead>
                <tbody>
                  {(["critical", "major", "minor"] as const).map((s) => (
                    <tr key={s} className="border-t">
                      <td className="py-2 capitalize">{s}</td>
                      <td className="py-2 text-right">
                        {o.anomalies_by_severity[s] ?? 0}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-slate-500 text-sm">
              No anomalies detected on the latest audits.
            </p>
          )}
        </section>
      </div>

      <section>
        <h3 className="text-lg font-medium mb-3">
          Ranking — worst datasets first
        </h3>
        {ranking.data && ranking.data.length > 0 ? (
          <div className="border rounded bg-white overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
                <tr>
                  <th className="text-left px-4 py-2">Dataset</th>
                  <th className="text-right px-4 py-2">Score</th>
                  <th className="text-right px-4 py-2">Coverage</th>
                  <th className="text-right px-4 py-2">Failed</th>
                  <th className="text-left px-4 py-2">Last audit</th>
                </tr>
              </thead>
              <tbody>
                {ranking.data.map((r) => (
                  <tr key={r.dataset_id} className="border-t">
                    <td className="px-4 py-2">
                      <Link
                        to={`/datasets/${r.dataset_id}`}
                        className="text-blue-600 hover:underline"
                      >
                        {r.dataset_name}
                      </Link>
                    </td>
                    <td className="px-4 py-2 text-right">
                      {r.global_score != null ? r.global_score.toFixed(1) : "—"}
                    </td>
                    <td className="px-4 py-2 text-right">
                      {r.coverage_rate != null
                        ? `${(r.coverage_rate * 100).toFixed(0)}%`
                        : "—"}
                    </td>
                    <td className="px-4 py-2 text-right">
                      {r.failed_rules ?? 0}
                    </td>
                    <td className="px-4 py-2 text-xs text-slate-500">
                      {r.latest_audit_created_at
                        ? new Date(r.latest_audit_created_at).toLocaleString()
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-slate-500 text-sm">No audits yet.</p>
        )}
      </section>
    </div>
  );
}

function KPI({
  label,
  value,
  sub,
  accent = "neutral",
}: {
  label: string;
  value: string | number;
  sub?: string;
  accent?: "neutral" | "good" | "warn" | "bad";
}) {
  const color = {
    neutral: "text-slate-900",
    good: "text-emerald-600",
    warn: "text-amber-600",
    bad: "text-red-600",
  }[accent];
  return (
    <div className="border rounded bg-white p-4">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={`text-2xl font-semibold mt-1 ${color}`}>{value}</div>
      {sub && <div className="text-xs text-slate-400 mt-1">{sub}</div>}
    </div>
  );
}
