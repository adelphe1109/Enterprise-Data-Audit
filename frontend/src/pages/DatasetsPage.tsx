import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useDatasets, useUploadDataset } from "../api/hooks";

export default function DatasetsPage() {
  const datasets = useDatasets();
  const upload = useUploadDataset();
  const inputRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);

  async function onFile(file: File) {
    setError(null);
    try {
      await upload.mutateAsync(file);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h2 className="text-xl font-semibold">Datasets</h2>
        <button
          className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm disabled:opacity-50"
          onClick={() => inputRef.current?.click()}
          disabled={upload.isPending}
        >
          {upload.isPending ? "Uploading…" : "Import CSV / Excel"}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.xlsx,.xls"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onFile(f);
            e.target.value = "";
          }}
        />
      </div>

      {error && (
        <div className="mb-4 p-3 bg-red-50 border border-red-200 text-red-700 text-sm rounded">
          {error}
        </div>
      )}

      {datasets.isLoading && <p className="text-slate-500">Loading…</p>}

      {datasets.data && datasets.data.length === 0 && (
        <p className="text-slate-500">No datasets yet. Import one above.</p>
      )}

      {datasets.data && datasets.data.length > 0 && (
        <ul className="divide-y border rounded bg-white">
          {datasets.data.map((ds) => (
            <li key={ds.id}>
              <Link
                to={`/datasets/${ds.id}`}
                className="block px-4 py-3 hover:bg-slate-50"
              >
                <div className="font-medium">{ds.name}</div>
                <div className="text-xs text-slate-500">
                  {ds.row_count.toLocaleString()} rows · {ds.column_count} cols
                  · {new Date(ds.created_at).toLocaleString()}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
