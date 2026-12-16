import { useState } from "react";
import { useParams, Link } from "react-router-dom";
import {
  useDataset,
  useProfile,
  useCreateProfile,
  useRules,
  useRuleTypes,
  useRunAudit,
  useAudits,
} from "../api/hooks";
import RuleCreateForm from "../components/RuleCreateForm";

export default function DatasetDetailPage() {
  const { id } = useParams<{ id: string }>();
  if (!id) return null;

  const dataset = useDataset(id);
  const profile = useProfile(id);
  const createProfile = useCreateProfile(id);
  const rules = useRules(id);
  const ruleTypes = useRuleTypes();
  const audits = useAudits(id);
  const runAudit = useRunAudit(id);
  const [showRuleForm, setShowRuleForm] = useState(false);

  if (dataset.isLoading) return <p className="text-slate-500">Loading…</p>;
  if (dataset.isError || !dataset.data)
    return <p className="text-red-600">Dataset not found.</p>;
  const ds = dataset.data;

  return (
    <div className="space-y-10">
      <div>
        <Link to="/datasets" className="text-sm text-blue-600 hover:underline">
          ← Datasets
        </Link>
        <h2 className="text-xl font-semibold mt-2">{ds.name}</h2>
        <p className="text-sm text-slate-500">
          {ds.row_count.toLocaleString()} rows · {ds.column_count} columns ·
          hash {ds.snapshot_hash.slice(0, 12)}…
        </p>
      </div>

      <section>
        <h3 className="text-lg font-medium mb-3">Profile</h3>
        {profile.isLoading && <p className="text-slate-500">Loading…</p>}

        {profile.isSuccess && profile.data === null && (
          <div>
            <p className="text-slate-600 mb-3">No profile yet.</p>
            <button
              className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm disabled:opacity-50"
              onClick={() => createProfile.mutate()}
              disabled={createProfile.isPending}
            >
              {createProfile.isPending ? "Profiling…" : "Profile this dataset"}
            </button>
          </div>
        )}

        {profile.data && <ProfileView profile={profile.data} />}
      </section>

      <section>
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-lg font-medium">Rules</h3>
          <button
            className="bg-blue-600 hover:bg-blue-700 text-white px-3 py-1.5 rounded text-sm"
            onClick={() => setShowRuleForm(true)}
            disabled={!ruleTypes.data}
          >
            New rule
          </button>
        </div>

        {rules.data && rules.data.length === 0 && (
          <p className="text-slate-500 text-sm">No rules yet.</p>
        )}

        {rules.data && rules.data.length > 0 && (
          <ul className="divide-y border rounded bg-white">
            {rules.data.map((r) => (
              <li
                key={r.id}
                className="px-4 py-2 flex items-center justify-between"
              >
                <div>
                  <span className="font-medium">{r.name}</span>
                  <span className="ml-2 text-xs text-slate-500">
                    {r.dimension} · {r.rule_type} · v{r.current_version}
                  </span>
                </div>
                <span className="text-xs text-slate-500">
                  {r.severity} · {r.is_active ? "active" : "inactive"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-lg font-medium">Audit history</h3>
          <button
            className="bg-blue-600 hover:bg-blue-700 text-white px-3 py-1.5 rounded text-sm disabled:opacity-50"
            onClick={() => runAudit.mutate(500)}
            disabled={runAudit.isPending || (rules.data?.length ?? 0) === 0}
          >
            {runAudit.isPending ? "Running…" : "Run audit"}
          </button>
        </div>
        {rules.data && rules.data.length === 0 && (
          <p className="text-slate-500 text-sm">
            Add at least one rule to run an audit.
          </p>
        )}
        {runAudit.isError && (
          <div className="text-sm text-red-600 mb-2">
            {String((runAudit.error as Error)?.message ?? "Audit failed")}
          </div>
        )}
        {audits.data && audits.data.length === 0 && (
          <p className="text-slate-500 text-sm">No audits yet.</p>
        )}
        {audits.data && audits.data.length > 0 && (
          <ul className="divide-y border rounded bg-white">
            {audits.data.map((a) => (
              <li key={a.id}>
                <Link
                  to={`/audits/${a.id}`}
                  className="block px-4 py-3 hover:bg-slate-50"
                >
                  <div className="flex items-center justify-between">
                    <div>
                      <span className="font-medium text-blue-600">
                        Audit {a.id.slice(0, 8)}
                      </span>
                      <span className="ml-2 text-xs text-slate-500">
                        {new Date(a.created_at).toLocaleString()}
                      </span>
                    </div>
                    <div className="text-sm">
                      score{" "}
                      <span className="font-medium">
                        {a.global_score != null
                          ? a.global_score.toFixed(1)
                          : "—"}
                      </span>
                      {" · "}
                      {a.passed_rules ?? 0} passed · {a.failed_rules ?? 0}{" "}
                      failed
                    </div>
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      {showRuleForm && ruleTypes.data && (
        <RuleCreateForm
          datasetId={id}
          ruleTypes={ruleTypes.data}
          onClose={() => setShowRuleForm(false)}
        />
      )}
    </div>
  );
}

function ProfileView({ profile }: { profile: any }) {
  return (
    <div className="border rounded bg-white">
      <div className="p-4 border-b grid grid-cols-3 gap-4">
        <Stat label="Rows" value={profile.row_count.toLocaleString()} />
        <Stat label="Columns" value={profile.column_count} />
        <Stat
          label="Duplicate rows"
          value={`${profile.duplicate_row_count.toLocaleString()} (${(profile.duplicate_row_rate * 100).toFixed(1)}%)`}
        />
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500 uppercase">
            <tr>
              <th className="text-left px-4 py-2">Column</th>
              <th className="text-left px-4 py-2">Type</th>
              <th className="text-right px-4 py-2">Nulls</th>
              <th className="text-right px-4 py-2">Distinct</th>
              <th className="text-right px-4 py-2">Outliers</th>
              <th className="text-right px-4 py-2">Min</th>
              <th className="text-right px-4 py-2">Max</th>
            </tr>
          </thead>
          <tbody>
            {profile.columns.map((c: any) => (
              <tr key={c.id} className="border-t">
                <td className="px-4 py-2 font-mono">{c.column_name}</td>
                <td className="px-4 py-2">{c.inferred_type}</td>
                <td className="px-4 py-2 text-right">
                  {(c.null_rate * 100).toFixed(1)}%
                </td>
                <td className="px-4 py-2 text-right">{c.distinct_count}</td>
                <td className="px-4 py-2 text-right">
                  {c.outlier_count || ""}
                </td>
                <td className="px-4 py-2 text-right text-xs">
                  {c.min_value ?? ""}
                </td>
                <td className="px-4 py-2 text-right text-xs">
                  {c.max_value ?? ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <div className="text-xs text-slate-500">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  );
}
