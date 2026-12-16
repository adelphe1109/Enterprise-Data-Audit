import { useDatasets } from "../api/hooks";

type Props = {
  schema: Record<string, any>;
  value: Record<string, unknown>;
  onChange: (v: Record<string, unknown>) => void;
};

export default function RuleTypeForm({ schema, value, onChange }: Props) {
  const properties: Record<string, any> = schema.properties ?? {};
  const required: string[] = schema.required ?? [];

  function set(field: string, v: unknown) {
    onChange({ ...value, [field]: v });
  }

  return (
    <div className="space-y-3">
      {Object.entries(properties).map(([field, prop]) => (
        <Field
          key={field}
          name={field}
          prop={prop}
          required={required.includes(field)}
          value={value[field]}
          onChange={(v) => set(field, v)}
        />
      ))}
    </div>
  );
}

function Field({
  name,
  prop,
  required,
  value,
  onChange,
}: {
  name: string;
  prop: any;
  required: boolean;
  value: unknown;
  onChange: (v: unknown) => void;
}) {
  const label = `${name}${required ? " *" : ""}`;

  if (prop.enum) {
    const cur = (value as string) ?? prop.default ?? prop.enum[0];
    return (
      <div>
        <label className="block text-xs text-slate-600 mb-1">{label}</label>
        <select
          value={cur}
          onChange={(e) => onChange(e.target.value)}
          className="w-full border rounded px-2 py-1.5 text-sm"
        >
          {prop.enum.map((v: string) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>
      </div>
    );
  }

  if (prop.type === "boolean") {
    const cur = (value as boolean) ?? prop.default ?? false;
    return (
      <div className="flex items-center gap-2">
        <input
          id={`f-${name}`}
          type="checkbox"
          checked={cur}
          onChange={(e) => onChange(e.target.checked)}
        />
        <label htmlFor={`f-${name}`} className="text-sm">
          {label}
        </label>
      </div>
    );
  }

  if (prop.type === "array") {
    const listVal = Array.isArray(value) ? (value as unknown[]) : [];
    return (
      <div>
        <label className="block text-xs text-slate-600 mb-1">
          {label} (comma-separated)
        </label>
        <input
          value={listVal.join(",")}
          onChange={(e) =>
            onChange(
              e.target.value
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean),
            )
          }
          className="w-full border rounded px-2 py-1.5 text-sm"
        />
      </div>
    );
  }

  if (prop.format === "uuid") {
    return (
      <DatasetSelect
        label={label}
        value={(value as string) ?? ""}
        onChange={onChange}
      />
    );
  }

  if (prop.type === "number" || prop.type === "integer") {
    return (
      <div>
        <label className="block text-xs text-slate-600 mb-1">{label}</label>
        <input
          type="number"
          value={(value as number | undefined) ?? ""}
          onChange={(e) =>
            onChange(e.target.value === "" ? undefined : Number(e.target.value))
          }
          className="w-full border rounded px-2 py-1.5 text-sm"
        />
      </div>
    );
  }

  return (
    <div>
      <label className="block text-xs text-slate-600 mb-1">{label}</label>
      <input
        value={(value as string) ?? ""}
        onChange={(e) => onChange(e.target.value)}
        className="w-full border rounded px-2 py-1.5 text-sm"
      />
    </div>
  );
}

function DatasetSelect({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  const ds = useDatasets();
  return (
    <div>
      <label className="block text-xs text-slate-600 mb-1">{label}</label>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full border rounded px-2 py-1.5 text-sm"
      >
        <option value="">— select a dataset —</option>
        {ds.data?.map((d) => (
          <option key={d.id} value={d.id}>
            {d.name} ({d.id.slice(0, 8)})
          </option>
        ))}
      </select>
    </div>
  );
}
