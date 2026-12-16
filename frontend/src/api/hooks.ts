import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export function useDatasets() {
  return useQuery({
    queryKey: ["datasets"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/datasets");
      if (error) throw error;
      return data!;
    },
  });
}

export function useDataset(id: string) {
  return useQuery({
    queryKey: ["dataset", id],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/datasets/{dataset_id}", {
        params: { path: { dataset_id: id } },
      });
      if (error) throw error;
      return data!;
    },
  });
}

export function useProfile(id: string) {
  return useQuery({
    queryKey: ["profile", id],
    queryFn: async () => {
      const { data, error, response } = await api.GET(
        "/api/datasets/{dataset_id}/profiles/latest",
        { params: { path: { dataset_id: id } } },
      );
      if (response.status === 404) return null;
      if (error) throw error;
      return data!;
    },
    retry: false,
  });
}

export function useCreateProfile(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { data, error } = await api.POST(
        "/api/datasets/{dataset_id}/profiles",
        { params: { path: { dataset_id: id } } },
      );
      if (error) throw error;
      return data!;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["profile", id] }),
  });
}

export function useRules(datasetId: string) {
  return useQuery({
    queryKey: ["rules", datasetId],
    queryFn: async () => {
      const { data, error } = await api.GET(
        "/api/datasets/{dataset_id}/rules",
        { params: { path: { dataset_id: datasetId } } },
      );
      if (error) throw error;
      return data!;
    },
  });
}

export function useRuleTypes() {
  return useQuery({
    queryKey: ["rule-types"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/rule-types");
      if (error) throw error;
      return data!;
    },
  });
}

export function useCreateRule(datasetId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: {
      name: string;
      description?: string | null;
      rule_type: string;
      severity: "minor" | "major" | "critical";
      is_active: boolean; // ← requis (aligné avec l'OpenAPI)
      params: Record<string, unknown>;
    }) => {
      const { data, error } = await api.POST(
        "/api/datasets/{dataset_id}/rules",
        {
          params: { path: { dataset_id: datasetId } },
          body: payload,
        },
      );
      if (error) throw error;
      return data!;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rules", datasetId] }),
  });
}

// Upload multipart : openapi-fetch exige bodySerializer pour FormData.
// On utilise fetch direct pour éviter le boilerplate.
export async function uploadDataset(file: File) {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/datasets/import", {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`Upload failed (${res.status}): ${detail}`);
  }
  return res.json();
}

export function useUploadDataset() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: uploadDataset,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["datasets"] }),
  });
}

export function useAudits(datasetId: string) {
  return useQuery({
    queryKey: ["audits", datasetId],
    queryFn: async () => {
      const { data, error } = await api.GET(
        "/api/datasets/{dataset_id}/audits",
        { params: { path: { dataset_id: datasetId } } },
      );
      if (error) throw error;
      return data!;
    },
  });
}

export function useAudit(auditId: string) {
  return useQuery({
    queryKey: ["audit", auditId],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/audits/{audit_id}", {
        params: { path: { audit_id: auditId } },
      });
      if (error) throw error;
      return data!;
    },
  });
}

export function useRunAudit(datasetId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (sampleLimit: number) => {
      const { data, error } = await api.POST(
        "/api/datasets/{dataset_id}/audits",
        {
          params: { path: { dataset_id: datasetId } },
          body: { sample_limit: sampleLimit },
        },
      );
      if (error) throw error;
      return data!;
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["audits", datasetId] });
      qc.invalidateQueries({ queryKey: ["dashboard-overview"] });
      qc.invalidateQueries({ queryKey: ["dashboard-ranking"] });
    },
  });
}

export function useAnomalies(resultId: string, page = 1, pageSize = 50) {
  return useQuery({
    queryKey: ["anomalies", resultId, page, pageSize],
    queryFn: async () => {
      const { data, error } = await api.GET(
        "/api/audit-results/{result_id}/anomalies",
        {
          params: {
            path: { result_id: resultId },
            query: { page, page_size: pageSize },
          },
        },
      );
      if (error) throw error;
      return data!;
    },
  });
}

export function useOverview() {
  return useQuery({
    queryKey: ["dashboard-overview"],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/dashboard/overview");
      if (error) throw error;
      return data!;
    },
  });
}

export function useRanking(limit = 10) {
  return useQuery({
    queryKey: ["dashboard-ranking", limit],
    queryFn: async () => {
      const { data, error } = await api.GET("/api/dashboard/ranking", {
        params: { query: { limit } },
      });
      if (error) throw error;
      return data!;
    },
  });
}

export function useEvolution(datasetId: string) {
  return useQuery({
    queryKey: ["dashboard-evolution", datasetId],
    queryFn: async () => {
      const { data, error } = await api.GET(
        "/api/dashboard/evolution/{dataset_id}",
        { params: { path: { dataset_id: datasetId } } },
      );
      if (error) throw error;
      return data!;
    },
  });
}

export function useCompare(auditAId: string, auditBId: string) {
  return useQuery({
    queryKey: ["compare", auditAId, auditBId],
    queryFn: async () => {
      const { data, error } = await api.GET(
        "/api/dashboard/compare/{audit_a_id}/{audit_b_id}",
        {
          params: {
            path: { audit_a_id: auditAId, audit_b_id: auditBId },
          },
        },
      );
      if (error) throw error;
      return data!;
    },
    enabled: !!auditAId && !!auditBId,
  });
}

export async function downloadAuditReport(auditId: string) {
  const res = await fetch(`/api/audits/${auditId}/report`);
  if (!res.ok) {
    throw new Error(`PDF download failed (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `audit-report-${auditId.slice(0, 8)}.pdf`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
