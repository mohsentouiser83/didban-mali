"use client";

import { useState, useRef, useContext, type DragEvent, type ChangeEvent } from "react";
import * as XLSX from "xlsx";
import { toast } from "sonner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./table";
import { Drawer } from "./drawer";
import { Button } from "./button";
import { Badge } from "./badge";
import { Select } from "./select";
import { Textarea } from "./input";
import {
  UploadSimpleIcon,
  FileXlsIcon,
  TableIcon,
  CheckCircleIcon,
  ArrowsClockwiseIcon,
  ClipboardTextIcon,
  SparkleIcon,
} from "@phosphor-icons/react";
import { persian } from "@/lib/utils";
import { ApiError } from "@/lib/api";
import {
  TableImportArchiveContext,
  TableImportColumnMapperContext,
  type TableImportFieldDef,
  type TableImportTarget,
} from "@/hooks/table-import-archive";

export type { TableImportFieldDef, TableImportTarget };

export interface ParsedTableImport {
  headers: string[];
  rows: (string | number)[][];
  totalRows: number;
  file?: File;
  columnMapping?: Record<string, string>;
}

/** Resolve column index from AI/user columnMapping first, falling back to header aliases. */
export function resolveImportedColumnIndex(
  parsed: ParsedTableImport,
  fieldKey: string,
  fallbackAliases: readonly string[] = [],
): number {
  const mappedHeader = parsed.columnMapping?.[fieldKey];
  if (mappedHeader) {
    const exact = parsed.headers.indexOf(mappedHeader);
    if (exact >= 0) return exact;
  }
  const normalizedHeaders = parsed.headers.map((h) => h.trim().toLowerCase());
  for (const alias of fallbackAliases) {
    const target = alias.toLowerCase();
    const idx = normalizedHeaders.findIndex((h) => h.includes(target));
    if (idx >= 0) return idx;
  }
  return -1;
}

export interface TableImportDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onImport: (data: ParsedTableImport) => void | Promise<void>;
  archiveOriginal: boolean;
  title?: string;
  importTarget?: TableImportTarget;
  importFields?: TableImportFieldDef[];
}

export function TableImportDialog({
  open,
  onOpenChange,
  onImport,
  archiveOriginal,
  title = "ورود اطلاعات از اکسل (Excel / CSV)",
  importTarget,
  importFields,
}: TableImportDialogProps) {
  const archive = useContext(TableImportArchiveContext);
  const mapColumns = useContext(TableImportColumnMapperContext);
  const submitting = useRef(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [activeTab, setActiveTab] = useState<"file" | "paste">("file");
  const [isDragging, setIsDragging] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [isMappingColumns, setIsMappingColumns] = useState(false);
  const [mappingFields, setMappingFields] = useState<TableImportFieldDef[]>([]);
  const [columnMapping, setColumnMapping] = useState<Record<string, string>>({});
  const [mappingSource, setMappingSource] = useState<"ai" | "heuristic_fallback" | null>(null);
  const [pastedText, setPastedText] = useState("");
  const [parsedData, setParsedData] = useState<ParsedTableImport | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const resetState = () => {
    if (submitting.current) return;
    setParsedData(null);
    setSelectedFile(null);
    setPastedText("");
    setIsProcessing(false);
    setIsMappingColumns(false);
    setMappingFields([]);
    setColumnMapping({});
    setMappingSource(null);
  };

  const resolveColumnMapping = async (data: ParsedTableImport) => {
    if ((!importTarget && !importFields?.length) || !mapColumns || !data.headers.length) return;
    setIsMappingColumns(true);
    setMappingFields(importFields ?? []);
    setColumnMapping({});
    setMappingSource(null);
    try {
      const response = await mapColumns({
        target_type: importTarget ?? "custom",
        headers: data.headers,
        sample_rows: data.rows.slice(0, 5),
        fields: importFields,
      });
      setMappingFields(response.fields?.length ? response.fields : (importFields ?? []));
      setColumnMapping(response.mapping ?? {});
      setMappingSource(response.source);
    } catch {
      // Non-blocking: user can still review or proceed without AI mapping
    } finally {
      setIsMappingColumns(false);
    }
  };

  const handleClose = () => {
    if (submitting.current) return;
    resetState();
    onOpenChange(false);
  };

  const processWorkbook = (workbook: XLSX.WorkBook, sourceFile?: File) => {
    const firstSheetName = workbook.SheetNames[0];
    if (!firstSheetName) {
      toast.error("فایل اکسل حاوی هیچ برگه‌ای نیست.");
      return;
    }
    const worksheet = workbook.Sheets[firstSheetName];
    // Read as 2D array
    const rawData = XLSX.utils.sheet_to_json<(string | number)[]>(worksheet, {
      header: 1,
      defval: "",
    });

    if (!rawData || !rawData.length) {
      toast.error("هیچ داده‌ای در فایل اکسل یافت نشد.");
      return;
    }

    // First non-empty row as headers
    const headerRowIndex = rawData.findIndex((r) => r && r.length > 0 && r.some((c) => String(c).trim() !== ""));
    if (headerRowIndex === -1) {
      toast.error("ردیف عنوان ستون‌ها یافت نشد.");
      return;
    }

    const headers = rawData[headerRowIndex].map((h, i) => String(h || "").trim() || `ستون ${persian(i + 1)}`);
    const rows = rawData
      .slice(headerRowIndex + 1)
      .filter((r) => r && r.length > 0 && r.some((c) => String(c).trim() !== ""))
      .map((r) => headers.map((_, i) => r[i] ?? ""));

    if (!rows.length) {
      toast.warning("عنوان ستون‌ها شناسایی شد اما ردیف داده‌ای یافت نشد.");
    }

    const fileToAttach = sourceFile || selectedFile || undefined;
    const nextData: ParsedTableImport = {
      headers,
      rows,
      totalRows: rows.length,
      file: fileToAttach,
    };
    setParsedData(nextData);
    toast.success(`${persian(rows.length)} ردیف و ${persian(headers.length)} ستون شناسایی شد.`);
    void resolveColumnMapping(nextData);
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    if (submitting.current) return;
    const file = e.target.files?.[0];
    if (!file) return;
    setSelectedFile(file);
    setIsProcessing(true);

    const reader = new FileReader();
    reader.onload = (evt) => {
      try {
        const buffer = evt.target?.result as ArrayBuffer;
        const workbook = XLSX.read(buffer, { type: "array" });
        processWorkbook(workbook, file);
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "خطا در خواندن فایل";
        toast.error(`خطا در پردازش فایل: ${msg}`);
      } finally {
        setIsProcessing(false);
      }
    };
    reader.onerror = () => {
      toast.error("خطا در بارگذاری فایل.");
      setIsProcessing(false);
    };
    reader.readAsArrayBuffer(file);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (submitting.current) return;
    const file = e.dataTransfer.files?.[0];
    if (!file) return;

    const ext = file.name.split(".").pop()?.toLowerCase();
    if (!["xlsx", "xls", "csv"].includes(ext || "")) {
      toast.error("تنها فایل‌های اکسل (.xlsx, .xls) یا CSV مجاز هستند.");
      return;
    }

    setSelectedFile(file);
    setIsProcessing(true);
    const reader = new FileReader();
    reader.onload = (evt) => {
      try {
        const buffer = evt.target?.result as ArrayBuffer;
        const workbook = XLSX.read(buffer, { type: "array" });
        processWorkbook(workbook, file);
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "خطا در خواندن فایل";
        toast.error(`خطا در پردازش فایل: ${msg}`);
      } finally {
        setIsProcessing(false);
      }
    };
    reader.readAsArrayBuffer(file);
  };

  const handleProcessPastedText = () => {
    if (!pastedText.trim()) {
      toast.error("لطفاً داده‌های کپی‌شده را در کادر متنی وارد نمایید.");
      return;
    }

    try {
      const lines = pastedText
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter((l) => l.length > 0);

      if (!lines.length) {
        toast.error("متنی برای پردازش یافت نشد.");
        return;
      }

      // Check delimiter (tab or comma)
      const firstLine = lines[0];
      const delimiter = firstLine.includes("\t") ? "\t" : ",";

      const headers = firstLine.split(delimiter).map((h, i) => h.trim() || `ستون ${persian(i + 1)}`);
      const rows = lines.slice(1).map((line) => {
        const parts = line.split(delimiter);
        return headers.map((_, i) => parts[i]?.trim() ?? "");
      });

      const nextData: ParsedTableImport = {
        headers,
        rows,
        totalRows: rows.length,
      };
      setParsedData(nextData);
      toast.success(`${persian(rows.length)} ردیف با موفقیت پردازش شد.`);
      void resolveColumnMapping(nextData);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "خطا در پردازش متن";
      toast.error(`خطا: ${msg}`);
    }
  };

  const handleConfirm = async () => {
    if (!parsedData || submitting.current || isMappingColumns) return;
    submitting.current = true;
    setIsSubmitting(true);
    try {
      if (archiveOriginal && archive && parsedData.file) await archive(parsedData.file);
      const cleanedMapping = Object.fromEntries(
        Object.entries(columnMapping).filter(([, header]) => header && header !== "__none__"),
      );
      await onImport(
        Object.keys(cleanedMapping).length > 0
          ? { ...parsedData, columnMapping: cleanedMapping }
          : parsedData,
      );
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "ورود فایل انجام نشد.");
      return;
    } finally {
      submitting.current = false;
      setIsSubmitting(false);
    }
    handleClose();
  };

  return (
    <Drawer
      open={open}
      onOpenChange={(v) => {
        if (!v) handleClose();
      }}
      title={title}
      className="max-w-2xl"
      footer={
        <div className="flex w-full flex-wrap items-center justify-between gap-2">
          {parsedData ? (
            <div className="flex items-center gap-2 text-xs text-muted">
              <CheckCircleIcon size={18} className="text-emerald" weight="fill" />
              <span>
                {persian(parsedData.totalRows)} ردیف و {persian(parsedData.headers.length)} ستون آماده ورود
              </span>
            </div>
          ) : (
            <div />
          )}
          <Button variant="secondary" onClick={handleClose}>
            انصراف
          </Button>
          <Button
            variant="primary"
            disabled={!parsedData || !parsedData.rows.length || isMappingColumns}
            busy={isSubmitting || isMappingColumns}
            onClick={() => void handleConfirm()}
            className="w-full gap-2"
          >
            <UploadSimpleIcon size={16} />
            {isMappingColumns ? "در حال تشخیص ستون‌ها..." : "تأیید و ورود به جدول"}
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        {/* Tab selection */}
        <div className="flex rounded-control border border-border bg-canvas/60 p-1">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={() => {
              setActiveTab("file");
              resetState();
            }}
            className={`flex flex-1 items-center justify-center gap-2 rounded-lg py-2 text-xs font-medium transition-colors ${
              activeTab === "file"
                ? "bg-surface text-primary shadow-xs"
                : "text-muted hover:text-foreground"
            }`}
          >
            <FileXlsIcon size={16} />
            بارگذاری فایل (.xlsx / .xls / .csv)
          </button>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={() => {
              setActiveTab("paste");
              resetState();
            }}
            className={`flex flex-1 items-center justify-center gap-2 rounded-lg py-2 text-xs font-medium transition-colors ${
              activeTab === "paste"
                ? "bg-surface text-primary shadow-xs"
                : "text-muted hover:text-foreground"
            }`}
          >
            <ClipboardTextIcon size={16} />
            چسباندن از اکسل
          </button>
        </div>

        {/* Content depending on tab */}
        {activeTab === "file" && !parsedData && (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={`cursor-pointer rounded-xl border-2 border-dashed p-8 text-center transition-colors ${
              isDragging
                ? "border-primary bg-primary-soft/40"
                : "border-border hover:border-primary/50 hover:bg-canvas/30"
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xls,.csv"
              onChange={handleFileChange}
              className="hidden"
            />
            <div className="mx-auto grid size-12 place-items-center rounded-2xl bg-primary-soft text-primary">
              <UploadSimpleIcon size={24} />
            </div>
            <h4 className="mt-3 text-sm font-medium text-foreground">
              {isProcessing ? "در حال پردازش فایل..." : "انتخاب فایل"}
            </h4>
          </div>
        )}

        {activeTab === "paste" && !parsedData && (
          <div className="space-y-3">
            <Textarea
              aria-label="داده‌های کپی‌شده از اکسل"
              dir="ltr"
              value={pastedText}
              onChange={(e) => setPastedText(e.target.value)}
              placeholder="کد	نام	مبلغ	تاریخ&#10;101	شرکت الف	1200000	1403/01/01"
              rows={6}
              className="w-full rounded-control border border-border bg-canvas/30 p-3 font-mono text-xs text-foreground placeholder:text-muted/60 focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
            />
            <Button
              variant="secondary"
              onClick={handleProcessPastedText}
              disabled={!pastedText.trim()}
              className="w-full gap-2 text-xs"
            >
              <ArrowsClockwiseIcon size={16} />
              پردازش متن کپی‌شده
            </Button>
          </div>
        )}

        {/* Parsed data preview */}
        {parsedData && (
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-medium text-foreground">
                <TableIcon size={16} className="text-primary" />
                <span>پیش‌نمایش داده‌های خوانده‌شده ({persian(parsedData.totalRows)} ردیف)</span>
              </div>
              <Button
                variant="ghost"
                onClick={resetState}
                className="h-7 text-[11px] text-muted hover:text-danger"
              >
                انتخاب مجدد فایل
              </Button>
            </div>

            <div className="max-h-56 overflow-auto">
              <Table toolbar={false} aria-label="پیش‌نمایش فایل" className="text-xs has-[tbody_td:not([colspan])]:min-w-0">
                <TableHeader>
                  <TableRow>
                    <TableHead filterable={false} sortable={false} pinnable={false}>ردیف</TableHead>
                    {parsedData.headers.map((header, index) => (
                      <TableHead key={index}>{header}</TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {parsedData.rows.slice(0, 8).map((row, rowIndex) => (
                    <TableRow key={rowIndex}>
                      <TableCell numeric>{persian(rowIndex + 1)}</TableCell>
                      {parsedData.headers.map((_, columnIndex) => (
                        <TableCell key={columnIndex}>{String(row[columnIndex] ?? "—")}</TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>

            {parsedData.totalRows > 8 && (
              <p className="text-center text-[11px] text-muted">
                و {persian(parsedData.totalRows - 8)} ردیف دیگر...
              </p>
            )}

            {(isMappingColumns || mappingFields.length > 0) && (
              <div className="space-y-2.5 rounded-xl border border-border bg-canvas/40 p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-foreground">
                    <SparkleIcon size={15} className="text-primary" weight="fill" />
                    <span>نگاشت ستون‌ها</span>
                  </div>
                  {isMappingColumns ? (
                    <Badge tone="neutral">در حال تشخیص با هوش مصنوعی...</Badge>
                  ) : mappingSource === "ai" ? (
                    <Badge tone="success">تشخیص هوش مصنوعی</Badge>
                  ) : mappingSource === "heuristic_fallback" ? (
                    <Badge tone="neutral">تشخیص خودکار</Badge>
                  ) : null}
                </div>
                {!isMappingColumns && mappingFields.length > 0 && (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {mappingFields.map((field) => (
                      <div key={field.key} className="flex items-center justify-between gap-2 text-xs">
                        <span className="truncate text-muted" title={field.description || field.label}>
                          {field.label}
                          {field.required ? <span className="text-danger"> *</span> : null}
                        </span>
                        <Select
                          className="w-40 shrink-0"
                          value={columnMapping[field.key] || "__none__"}
                          onValueChange={(val) =>
                            setColumnMapping((prev) => ({
                              ...prev,
                              [field.key]: val === "__none__" ? "" : val,
                            }))
                          }
                          options={[
                            { value: "__none__", label: "— انتخاب نشده —" },
                            ...parsedData.headers.map((header) => ({ value: header, label: header })),
                          ]}
                        />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </Drawer>
  );
}
