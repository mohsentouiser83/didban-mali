"use client";

import { useMemo, useRef, useState, type ChangeEvent } from "react";
import { Drawer } from "@/components/ui/drawer";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorState } from "@/components/ui/content-states";
import { notify } from "@/components/ui/sonner";
import { api, ApiError, type ImportPreview, type ImportQuestion } from "@/lib/api";
import { useWorkspace } from "@/hooks/workspace";
import { CheckCircleIcon, FileArrowUpIcon, QuestionIcon, ShieldCheckIcon } from "@phosphor-icons/react";

const SUPPORTED = new Set(["employees", "dimensions", "counterparties"]);

type InterpretResult = {
  file_id: string;
  mapping_digest?: string | null;
  questions: ImportQuestion[];
  sheets: Array<{
    profile: { sheet: string; columns?: Array<{ header?: string }> };
    mapping?: { mapping: Record<string, string>; field_confidence: Record<string, number>; family: string };
    interpretation_id?: string | null;
  }>;
};

export function TemplateFreeImportDrawer({
  open,
  onOpenChange,
  targetFamily,
  entryPoint,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  targetFamily: string;
  entryPoint: string;
}) {
  const workspace = useWorkspace();
  const inputRef = useRef<HTMLInputElement>(null);
  const [session, setSession] = useState<{ id: string; version: number; state: string } | null>(null);
  const [fileId, setFileId] = useState("");
  const [filename, setFilename] = useState("");
  const [interpretation, setInterpretation] = useState<InterpretResult | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [selectedQuestion, setSelectedQuestion] = useState<ImportQuestion | null>(null);
  const [mappingState, setMappingState] = useState<Record<string, string>>({});
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const selectedSheet = interpretation?.sheets[0];
  const mapping = useMemo(() => selectedSheet?.mapping?.mapping ?? {}, [selectedSheet]);
  const mappingDigest = interpretation?.mapping_digest ?? "";
  const questions = interpretation?.questions ?? [];
  const canCommit = Boolean(preview && session && SUPPORTED.has(selectedSheet?.mapping?.family ?? targetFamily));
  const inputOptions = useMemo(
    () => Object.values(mapping).map((header) => ({ value: header, label: header })),
    [mapping],
  );

  function reset() {
    setSession(null); setFileId(""); setFilename(""); setInterpretation(null); setPreview(null); setSelectedQuestion(null); setMappingState({}); setAnswer(""); setError("");
  }
  function close(value: boolean) { if (!value && !busy) { reset(); onOpenChange(false); } else onOpenChange(value); }

  async function createSession() {
    const companyPath = workspace.companyPath("import-sessions");
    if (!companyPath) throw new Error("شرکت انتخاب نشده است.");
    return api<{ id: string; version: number; state: string }>(companyPath + `?entry_point=${encodeURIComponent(entryPoint)}&target_family=${encodeURIComponent(targetFamily)}`, { method: "POST" });
  }

  async function handleFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy(true); setError("");
    try {
      const created = session ?? await createSession();
      setSession(created);
      const form = new FormData(); form.append("file", file);
      const uploaded = await api<{ id: string; name: string }>(workspace.companyPath(`import-sessions/${created.id}/files`)!, { method: "POST", body: form });
      setFileId(uploaded.id); setFilename(uploaded.name);
      const result = await api<InterpretResult>(workspace.companyPath(`import-sessions/${created.id}/files/${uploaded.id}/interpret`)!, { method: "POST", body: { target_hint: targetFamily }, version: created.version });
      setInterpretation(result);
      setMappingState(result.sheets[0]?.mapping?.mapping ?? {});
      setSession((current) => current ? { ...current, version: result.questions.length ? current.version + result.questions.length : current.version } : current);
      notify.success("فایل برای بررسی آماده شد.");
    } catch (caught) { setError(caught instanceof ApiError ? caught.message : "ورود فایل انجام نشد."); }
    finally { setBusy(false); }
  }

  async function answerQuestion() {
    if (!selectedQuestion || !session || !answer) return;
    setBusy(true); setError("");
    try {
      const result = await api<{ session_version: number }>(workspace.companyPath(`import-sessions/${session.id}/questions/${selectedQuestion.id}/answer`)!, { method: "POST", body: { value: answer, expected_version: selectedQuestion.expected_version }, version: session.version });
      setSession({ ...session, version: result.session_version }); setSelectedQuestion(null); setAnswer("");
      if (fileId) {
        const next = await api<InterpretResult>(workspace.companyPath(`import-sessions/${session.id}/files/${fileId}/interpret`)!, { method: "POST", body: { target_hint: targetFamily }, version: result.session_version });
        setInterpretation(next);
      }
    } catch (caught) { setError(caught instanceof ApiError ? caught.message : "پاسخ ثبت نشد."); }
    finally { setBusy(false); }
  }

  async function revise() {
    if (!session || !fileId || !selectedSheet) return;
    setBusy(true); setError("");
    try {
      const result = await api<{ output_digest: string; session_version: number }>(workspace.companyPath(`import-sessions/${session.id}/mapping-revision`)!, { method: "POST", body: { file_id: fileId, sheet_name: selectedSheet.profile.sheet, mapping: mappingState, expected_version: session.version }, version: session.version });
      setInterpretation((current) => current ? { ...current, mapping_digest: result.output_digest } : current);
      setSession({ ...session, version: result.session_version });
      notify.success("نگاشت جدید ثبت شد.");
    } catch (caught) { setError(caught instanceof ApiError ? caught.message : "اصلاح نگاشت ثبت نشد."); }
    finally { setBusy(false); }
  }

  async function validate() {
    if (!session || !fileId) return;
    setBusy(true); setError("");
    try {
      const result = await api<ImportPreview>(workspace.companyPath(`import-sessions/${session.id}/files/${fileId}/validate`)!, { method: "POST", body: {}, version: session.version });
      setPreview(result); setSession({ ...session, version: session.version + 1 });
    } catch (caught) { setError(caught instanceof ApiError ? caught.message : "پیش‌نمایش ساخته نشد."); }
    finally { setBusy(false); }
  }

  async function confirmAndCommit() {
    if (!session || !preview || !mappingDigest) return;
    setBusy(true); setError("");
    try {
      const confirmed = await api<{ confirmation_id: string; version: number }>(workspace.companyPath(`import-sessions/${session.id}/confirm-preview`)!, { method: "POST", body: { preview_version: preview.version, mapping_digest: mappingDigest, validation_digest: (preview as ImportPreview & { digest?: string }).digest ?? "", expected_version: session.version }, version: session.version });
      if (canCommit) {
        await api(workspace.companyPath(`import-sessions/${session.id}/commit`)!, { method: "POST", body: { confirmation_id: confirmed.confirmation_id }, version: confirmed.version });
      }
      notify.success(canCommit ? "ورود با موفقیت ثبت شد." : "پیش‌نمایش تأیید شد."); close(false);
    } catch (caught) { setError(caught instanceof ApiError ? caught.message : "تأیید انجام نشد."); }
    finally { setBusy(false); }
  }

  return <Drawer open={open} onOpenChange={close} title="ورود بدون Template" className="max-w-3xl">
    <div className="space-y-5">
      {error && <ErrorState message={error} />}
      {!fileId ? <button type="button" className="flex min-h-40 w-full flex-col items-center justify-center rounded-panel border-2 border-dashed border-border bg-canvas text-muted transition-colors hover:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary" onClick={() => inputRef.current?.click()}>
        <FileArrowUpIcon size={28} className="text-primary" aria-hidden />
        <span className="mt-3 text-sm font-medium text-foreground">انتخاب فایل Excel یا CSV</span>
        <span className="mt-1 text-xs text-muted">{busy ? "در حال پردازش..." : "شروع از جدول مرتبط"}</span>
        <input ref={inputRef} className="hidden" type="file" accept=".xlsx,.xls,.csv" onChange={handleFile} />
      </button> : <>
        <div className="flex items-center justify-between rounded-panel border border-border bg-surface p-4"><div><div className="text-sm font-medium text-foreground">{filename}</div><div className="text-xs text-muted">{selectedSheet?.profile.sheet}</div></div><Badge tone="success"><CheckCircleIcon size={14} /> آماده بررسی</Badge></div>
        {questions.length > 0 && <div className="space-y-2 rounded-panel border border-warning/30 bg-warning-soft p-4"><div className="flex items-center gap-2 text-sm font-medium text-foreground"><QuestionIcon size={18} className="text-warning" /> سؤال مسدودکننده</div>{questions.map((question) => <Button key={question.id} variant="secondary" className="w-full justify-between" onClick={() => { setSelectedQuestion(question); setAnswer(""); }}>{question.prompt}<span>{question.sheet_name}</span></Button>)}</div>}
        {selectedQuestion && <div className="space-y-3 rounded-panel border border-border bg-canvas p-4"><Field label={selectedQuestion.prompt} id="import-answer" required><Select id="import-answer" value={answer} onValueChange={setAnswer} options={selectedQuestion.options.map((option) => ({ value: option.key, label: option.label }))} /></Field><Button variant="primary" busy={busy} disabled={!answer} onClick={() => void answerQuestion()}>ثبت پاسخ</Button></div>}
        <div className="rounded-panel border border-border bg-surface p-4"><div className="mb-3 flex items-center gap-2 text-sm font-medium text-foreground"><ShieldCheckIcon size={18} className="text-primary" /> نگاشت ستون‌ها</div>{Object.entries(mapping).map(([field, header]) => <div key={field} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center gap-3 border-b border-border py-2 text-xs last:border-0"><span className="text-muted">{field}</span><Select value={mappingState[field] ?? header} onValueChange={(value) => setMappingState((current) => ({ ...current, [field]: value }))} options={inputOptions} /></div>)}</div>
        {preview && <div className="space-y-3"><div className="grid grid-cols-3 gap-2"><Badge tone="neutral">ردیف: {preview.summary.row_count}</Badge><Badge tone="success">معتبر: {preview.summary.valid_row_count}</Badge><Badge tone={preview.summary.error_count ? "danger" : "neutral"}>خطا: {preview.summary.error_count}</Badge></div><div className="max-h-64 overflow-auto"><Table aria-label="پیش‌نمایش ورود"><TableHeader><TableRow>{Object.keys(preview.rows[0]?.values ?? {}).map((key) => <TableHead key={key}>{key}</TableHead>)}</TableRow></TableHeader><TableBody>{preview.rows.slice(0, 8).map((row) => <TableRow key={row.source_row}>{Object.values(row.values).map((value, index) => <TableCell key={index}>{value ?? "—"}</TableCell>)}</TableRow>)}</TableBody></Table></div></div>}
        <div className="flex flex-wrap gap-2"><Button variant="secondary" busy={busy} onClick={() => void revise()}>ذخیرهٔ نگاشت</Button><Button variant="secondary" busy={busy} onClick={() => void validate()}>ساخت پیش‌نمایش</Button>{preview && preview.summary.error_count === 0 && <Button variant="primary" busy={busy} onClick={() => void confirmAndCommit()}>{canCommit ? "تأیید و ثبت اطلاعات" : "تأیید پیش‌نمایش"}</Button>}</div>
      </>}
    </div>
  </Drawer>;
}
