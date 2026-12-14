import type { StoredAnalysisRecord, StoredDocumentRef } from "../types/api";

const ANALYSES_KEY = "buildwise_analyses_history_v1";
const DOCUMENTS_KEY = "buildwise_staged_documents_v1";

export function loadAnalysisHistory(): StoredAnalysisRecord[] {
  try {
    const raw = localStorage.getItem(ANALYSES_KEY);
    return raw ? (JSON.parse(raw) as StoredAnalysisRecord[]) : [];
  } catch {
    return [];
  }
}

export function saveAnalysisRecord(record: StoredAnalysisRecord): void {
  const existing = loadAnalysisHistory();
  const updated = [record, ...existing.filter((r) => r.id !== record.id)].slice(0, 25);
  localStorage.setItem(ANALYSES_KEY, JSON.stringify(updated));
}

export function loadStagedDocuments(): StoredDocumentRef[] {
  try {
    const raw = localStorage.getItem(DOCUMENTS_KEY);
    return raw ? (JSON.parse(raw) as StoredDocumentRef[]) : [];
  } catch {
    return [];
  }
}

export function upsertStagedDocument(doc: StoredDocumentRef): void {
  const existing = loadStagedDocuments();
  const updated = [doc, ...existing.filter((d) => d.document_id !== doc.document_id)].slice(
    0,
    50
  );
  localStorage.setItem(DOCUMENTS_KEY, JSON.stringify(updated));
}
