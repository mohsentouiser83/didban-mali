export type Topic = 'margin' | 'cash' | 'purchasing' | 'collections';
export type FinancialFact = { key: string; label: string; amount_irr: string | null; source_path: string; day: string | null; source_id: string | null; reason: string | null; position: number | null };
export type FinancialExplanation = { topic: Topic; title: string; as_of: string; start_date: string | null; status: string; text: string; facts: FinancialFact[]; coverage_limits: string[]; source_version: string; policy_version: number };
export type JournalEvidence = { journal_id: string; journal_version: number; journal_digest: string; journal_number: string | null; document_date: string; position: number; account_code: string; account_title: string; side: string; amount_irr: string; opening: boolean };
