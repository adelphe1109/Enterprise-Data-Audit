import { useState } from "react";
import { useCreateRule } from "../api/hooks";
import RuleTypeForm from "./RuleTypeForm";

type RuleType = {
  rule_type: string;
  dimension: string;
  description: string;
  params_schema: Record<string, any>;
};

type Props = {
  datasetId: string;
  ruleTypes: RuleType[];
  onClose: () => void;
};

export default function RuleCreateForm({
  datasetId,
  ruleTypes,
  onClose,
}: Props) {
  const createRule = useCreateRule(datasetId);
  const [ruleType, setRuleType] = useState(ruleTypes[0]?.rule_type ?? "");
  const [name, setName] = useState("");
  const [severity, setSeverity] = useState<"minor" | "major" | "critical">(
    "major",
  );
  const [params, setParams] = useState<Record<string, unknown>>({});
  const [error, setError] = useState<string | null>(null);

  const info = ruleTypes.find((rt) => rt.rule_type === ruleType);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await createRule.mutateAsync({
        name,
        rule_type: ruleType,
        severity,
        params,
        is_active: true,
      });
      onClose();
    } catch (e: any) {
      setError(e?.message ?? "Creation failed");
    }
  }

  return (
    <div className="fixed inset-0 bg-black/30 flex items-center justify-center p-4 z-50">
      <div className="bg-white rounded shadow-xl max-w-xl w-full max-h-[90vh] overflow-y-auto">
        <form onSubmit={submit} className="p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-medium">New rule</h3>
            <button
              type="button"
              onClick={onClose}
              className="text-slate-400 hover:text-slate-600 text-xl leading-none"
            >
              ✕
            </button>
          </div>

          <div>
            <label className="block text-sm font-medium mb-1">Type</label>
            <select
              value={ruleType}
              onChange={(e) => {
                setRuleType(e.target.value);
                setParams({});
              }}
              className="w-full border rounded px-3 py-2 text-sm"
            >
              {ruleTypes.map((rt) => (
                <option key={rt.rule_type} value={rt.rule_type}>
                  {rt.rule_type} — {rt.dimension}
                </option>
              ))}
            </select>
            {info && (
              <p className="text-xs text-slate-500 mt-1">{info.description}</p>
            )}
          </div>

          <div>
            <label className="block text-sm font-medium mb-1">Name</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              className="w-full border rounded px-3 py-2 text-sm"
            />
          </div>

          <div>
            <label className="block text-sm font-medium mb-1">Severity</label>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value as any)}
              className="w-full border rounded px-3 py-2 text-sm"
            >
              <option value="minor">minor</option>
              <option value="major">major</option>
              <option value="critical">critical</option>
            </select>
          </div>

          {info && (
            <div>
              <label className="block text-sm font-medium mb-1">Params</label>
              <RuleTypeForm
                schema={info.params_schema}
                value={params}
                onChange={setParams}
              />
            </div>
          )}

          {error && (
            <div className="p-2 bg-red-50 border border-red-200 text-red-700 text-sm rounded">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-sm text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createRule.isPending}
              className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm disabled:opacity-50"
            >
              {createRule.isPending ? "Creating…" : "Create"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
