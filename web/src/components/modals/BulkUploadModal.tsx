"use client";

import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Upload,
  X,
} from "lucide-react";
import { apiFetch, downloadWithAuth } from "@/lib/api";

interface BulkUploadModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

interface EmployeeOption {
  id: string;
  full_name: string;
  role: string;
  is_active: boolean;
}

interface StatusOption {
  id: string;
  name: string;
  is_default: boolean;
}

export function BulkUploadModal({ open, onClose, onSuccess }: BulkUploadModalProps) {
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [file, setFile] = useState<File | null>(null);
  const [batchId, setBatchId] = useState<string | null>(null);
  const [headers, setHeaders] = useState<string[]>([]);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [sampleRows, setSampleRows] = useState<Record<string, string>[]>([]);
  const [previewData, setPreviewData] = useState<any>(null);
  const [duplicatePolicy, setDuplicatePolicy] = useState<"SKIP" | "UPDATE" | "IMPORT_ANYWAY">("SKIP");
  const [assignmentMode, setAssignmentMode] = useState<
    "UNASSIGNED" | "SINGLE" | "EQUAL_SPLIT" | "CUSTOM_COUNT"
  >("EQUAL_SPLIT");
  const [selectedAgents, setSelectedAgents] = useState<string[]>([]);
  const [customCounts, setCustomCounts] = useState<Record<string, number>>({});
  const [defaultStatusId, setDefaultStatusId] = useState<string>("");
  const [sourceTag, setSourceTag] = useState("Excel Import");
  const [batchName, setBatchName] = useState("");
  const [employees, setEmployees] = useState<EmployeeOption[]>([]);
  const [statuses, setStatuses] = useState<StatusOption[]>([]);
  const [jobStatus, setJobStatus] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setStep(1);
    setFile(null);
    setBatchId(null);
    setPreviewData(null);
    setJobStatus(null);
    setError(null);
    Promise.all([
      apiFetch<EmployeeOption[]>("/employees").catch(() => []),
      apiFetch<any>("/settings/metadata").catch(() => ({ statuses: [] })),
    ]).then(([emps, meta]) => {
      const active = emps.filter((e) => e.is_active);
      setEmployees(active);
      const agents = active.filter((e) => e.role === "AGENT").map((e) => e.id);
      setSelectedAgents(agents.slice(0, 2));
      const sts: StatusOption[] = meta.statuses || [];
      setStatuses(sts);
      const def = sts.find((s) => s.is_default) || sts[0];
      if (def) setDefaultStatusId(def.id);
    });
  }, [open]);

  if (!open) return null;

  const handleUploadFile = async (chosenFile: File) => {
    setError(null);
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", chosenFile);
      const res = await apiFetch<any>("/imports/upload", {
        method: "POST",
        body: fd,
      });
      setFile(chosenFile);
      setBatchId(res.batch_id);
      setHeaders(res.headers || []);
      setMapping(res.suggested_mapping || {});
      setSampleRows(res.sample_rows || []);
      setBatchName(chosenFile.name.replace(/\.[^.]+$/, ""));
      setStep(2);
    } catch (e: any) {
      setError(e.message || "Failed to parse file");
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    if (!batchId) return;
    if (!mapping.phone) {
      setError("Phone column mapping is mandatory.");
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const res = await apiFetch(`/imports/${batchId}/preview`, {
        method: "POST",
        body: JSON.stringify({ column_mapping: mapping }),
      });
      setPreviewData(res);
      setStep(3);
    } catch (e: any) {
      setError(e.message || "Preview failed");
    } finally {
      setBusy(false);
    }
  };

  const handleExecuteImport = async () => {
    if (!batchId) return;
    setError(null);
    setBusy(true);
    try {
      await apiFetch(`/imports/${batchId}/execute`, {
        method: "POST",
        body: JSON.stringify({
          column_mapping: mapping,
          duplicate_policy: duplicatePolicy,
          assignment_mode: assignmentMode,
          agent_ids: selectedAgents,
          custom_counts: customCounts,
          default_status_id: defaultStatusId || undefined,
          source_tag: sourceTag,
          batch_name: batchName,
        }),
      });
      setJobStatus({ status: "PROCESSING", processed_rows: 0, total_rows: previewData?.total_rows || 1 });
      const poll = async () => {
        const st = await apiFetch(`/imports/${batchId}/status`);
        setJobStatus(st);
        if (st.status === "PROCESSING" || st.status === "PENDING") {
          setTimeout(poll, 700);
        } else {
          setBusy(false);
          if (st.status === "COMPLETED") {
            onSuccess?.();
          }
        }
      };
      setTimeout(poll, 400);
    } catch (e: any) {
      setError(e.message || "Import failed");
      setBusy(false);
    }
  };

  const toggleAgent = (id: string) => {
    setSelectedAgents((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const CRM_FIELDS = [
    { key: "phone", label: "Phone Number *", required: true },
    { key: "name", label: "Lead Name" },
    { key: "email", label: "Email" },
    { key: "source", label: "Source" },
    { key: "tags", label: "Tags (comma-separated)" },
    { key: "city", label: "City" },
    { key: "notes", label: "Initial Notes" },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 backdrop-blur-sm p-4">
      <div className="w-full max-w-3xl bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-blue-50 dark:bg-blue-950 text-blue-600 flex items-center justify-center">
              <FileSpreadsheet className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold">Bulk Lead Upload (Excel / CSV)</h2>
              <p className="text-xs text-slate-500">
                Step {step} of 4 — Max 10 MB / 50,000 rows
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-500"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-6 py-3 bg-slate-50 dark:bg-slate-950/60 border-b border-slate-200 dark:border-slate-800 grid grid-cols-4 gap-2 text-xs font-medium">
          {[
            [1, "1. Upload File"],
            [2, "2. Map Columns"],
            [3, "3. Validate"],
            [4, "4. Assign & Import"],
          ].map(([num, label]) => (
            <div
              key={num}
              className={`px-3 py-1.5 rounded-lg text-center ${
                step === num
                  ? "bg-blue-600 text-white"
                  : step > (num as number)
                  ? "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300"
                  : "text-slate-500"
              }`}
            >
              {label}
            </div>
          ))}
        </div>

        <div className="p-6 max-h-[70vh] overflow-y-auto space-y-4">
          {error && (
            <div className="flex items-center gap-2 p-3 rounded-xl bg-red-50 dark:bg-red-950/50 text-red-700 dark:text-red-300 text-sm border border-red-200 dark:border-red-900">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {step === 1 && (
            <div className="space-y-4">
              <label className="flex flex-col items-center justify-center border-2 border-dashed border-blue-300 dark:border-blue-800 rounded-2xl p-10 bg-blue-50/40 dark:bg-blue-950/20 cursor-pointer hover:bg-blue-50 transition">
                <Upload className="w-10 h-10 text-blue-600 mb-3" />
                <span className="text-sm font-semibold text-slate-800 dark:text-slate-100">
                  {busy ? "Uploading & parsing..." : "Click to choose .xlsx or .csv file"}
                </span>
                <span className="text-xs text-slate-500 mt-1">
                  Duplicate numbers are detected automatically before import
                </span>
                <input
                  type="file"
                  accept=".xlsx,.xls,.csv"
                  className="hidden"
                  disabled={busy}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadFile(f);
                  }}
                />
              </label>

              <div className="flex items-center justify-between p-4 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-800">
                <div>
                  <p className="text-sm font-medium">Need a sample format?</p>
                  <p className="text-xs text-slate-500">
                    Download ready-to-use Excel or CSV headers
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => downloadWithAuth("/imports/sample-template?format=csv", "leads_sample.csv")}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-medium hover:bg-white dark:hover:bg-slate-800 flex items-center gap-1.5"
                  >
                    <Download className="w-3.5 h-3.5" /> CSV
                  </button>
                  <button
                    onClick={() => downloadWithAuth("/imports/sample-template?format=xlsx", "leads_sample.xlsx")}
                    className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-700 flex items-center gap-1.5"
                  >
                    <Download className="w-3.5 h-3.5" /> Excel (.xlsx)
                  </button>
                </div>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <div className="text-sm text-slate-600 dark:text-slate-300">
                File: <span className="font-semibold">{file?.name}</span> — Auto-detected column mapping below. Phone is mandatory.
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {CRM_FIELDS.map((f) => (
                  <div
                    key={f.key}
                    className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-800/40"
                  >
                    <label className="block text-xs font-semibold mb-1.5">
                      {f.label}
                    </label>
                    <select
                      value={mapping[f.key] || ""}
                      onChange={(e) =>
                        setMapping((prev) => ({ ...prev, [f.key]: e.target.value }))
                      }
                      className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1.5 text-sm"
                    >
                      <option value="">-- Skip field --</option>
                      {headers.map((h) => (
                        <option key={h} value={h}>
                          {h}
                        </option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>

              {sampleRows.length > 0 && (
                <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-100 dark:bg-slate-800">
                      <tr>
                        {headers.map((h) => (
                          <th key={h} className="px-3 py-2 text-left font-semibold">
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {sampleRows.slice(0, 3).map((r, i) => (
                        <tr key={i} className="border-t border-slate-200 dark:border-slate-800">
                          {headers.map((h) => (
                            <td key={h} className="px-3 py-1.5 text-slate-600 dark:text-slate-300">
                              {r[h]}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {step === 3 && previewData && (
            <div className="space-y-4">
              <div className="grid grid-cols-4 gap-3">
                {[
                  ["Total Rows", previewData.total_rows, "bg-slate-100 text-slate-800"],
                  ["Valid New", previewData.valid_rows, "bg-emerald-50 text-emerald-700"],
                  ["Duplicates", previewData.duplicate_rows, "bg-amber-50 text-amber-700"],
                  ["Invalid", previewData.invalid_rows, "bg-red-50 text-red-700"],
                ].map(([lbl, val, cls]) => (
                  <div key={String(lbl)} className={`p-3 rounded-xl ${cls}`}>
                    <div className="text-xs font-medium">{lbl}</div>
                    <div className="text-2xl font-bold mt-0.5">{val}</div>
                  </div>
                ))}
              </div>

              <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 space-y-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Duplicate Phone Policy
                </p>
                <div className="grid grid-cols-3 gap-2">
                  {[
                    ["SKIP", "Skip Duplicates"],
                    ["UPDATE", "Update Existing"],
                    ["IMPORT_ANYWAY", "Import Anyway"],
                  ].map(([val, lbl]) => (
                    <button
                      key={val}
                      onClick={() => setDuplicatePolicy(val as any)}
                      className={`px-3 py-2 rounded-xl text-xs font-semibold border transition ${
                        duplicatePolicy === val
                          ? "bg-blue-600 text-white border-blue-600"
                          : "border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>

              <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800 max-h-56">
                <table className="w-full text-xs">
                  <thead className="bg-slate-100 dark:bg-slate-800 sticky top-0">
                    <tr>
                      <th className="px-3 py-2 text-left">Row</th>
                      <th className="px-3 py-2 text-left">Name</th>
                      <th className="px-3 py-2 text-left">Phone</th>
                      <th className="px-3 py-2 text-left">State</th>
                      <th className="px-3 py-2 text-left">Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {previewData.preview.map((p: any) => (
                      <tr key={p.row_num} className="border-t border-slate-200 dark:border-slate-800">
                        <td className="px-3 py-1.5">{p.row_num}</td>
                        <td className="px-3 py-1.5 font-medium">{p.name}</td>
                        <td className="px-3 py-1.5">{p.normalized_phone || p.raw_phone}</td>
                        <td className="px-3 py-1.5">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                              p.state === "VALID"
                                ? "bg-emerald-100 text-emerald-700"
                                : p.state === "DUPLICATE"
                                ? "bg-amber-100 text-amber-700"
                                : "bg-red-100 text-red-700"
                            }`}
                          >
                            {p.state}
                          </span>
                        </td>
                        <td className="px-3 py-1.5 text-slate-500">{p.reason || "Ready"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="space-y-4">
              {!jobStatus ? (
                <>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-semibold mb-1">Batch Name</label>
                      <input
                        value={batchName}
                        onChange={(e) => setBatchName(e.target.value)}
                        className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold mb-1">Default Status</label>
                      <select
                        value={defaultStatusId}
                        onChange={(e) => setDefaultStatusId(e.target.value)}
                        className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm"
                      >
                        {statuses.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold mb-1">Source Tag</label>
                      <input
                        value={sourceTag}
                        onChange={(e) => setSourceTag(e.target.value)}
                        className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm"
                      />
                    </div>
                  </div>

                  <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 space-y-3">
                    <label className="block text-xs font-semibold uppercase text-slate-500">
                      Lead Assignment Strategy
                    </label>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                      {[
                        ["UNASSIGNED", "Unassigned"],
                        ["SINGLE", "One Employee"],
                        ["EQUAL_SPLIT", "Equal Split"],
                        ["CUSTOM_COUNT", "Custom Count"],
                      ].map(([m, lbl]) => (
                        <button
                          key={m}
                          onClick={() => setAssignmentMode(m as any)}
                          className={`px-3 py-2 rounded-xl text-xs font-semibold border ${
                            assignmentMode === m
                              ? "bg-blue-600 text-white border-blue-600"
                              : "border-slate-200 dark:border-slate-700"
                          }`}
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>

                    {assignmentMode !== "UNASSIGNED" && (
                      <div className="space-y-2 pt-2">
                        {employees.map((emp) => (
                          <div
                            key={emp.id}
                            className="flex items-center justify-between p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40"
                          >
                            <label className="flex items-center gap-2 text-sm cursor-pointer">
                              <input
                                type={assignmentMode === "SINGLE" ? "radio" : "checkbox"}
                                name="import-agent"
                                checked={selectedAgents.includes(emp.id)}
                                onChange={() =>
                                  assignmentMode === "SINGLE"
                                    ? setSelectedAgents([emp.id])
                                    : toggleAgent(emp.id)
                                }
                              />
                              <span className="font-medium">{emp.full_name}</span>
                              <span className="text-xs text-slate-500">({emp.role})</span>
                            </label>
                            {assignmentMode === "CUSTOM_COUNT" && (
                              <input
                                type="number"
                                min={0}
                                placeholder="Count"
                                value={customCounts[emp.id] || ""}
                                onChange={(e) =>
                                  setCustomCounts((prev) => ({
                                    ...prev,
                                    [emp.id]: Number(e.target.value || 0),
                                  }))
                                }
                                className="w-24 rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-xs"
                              />
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="p-6 rounded-2xl bg-blue-50/70 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-900 space-y-4">
                  <div className="flex items-center gap-3">
                    <CheckCircle2 className="w-7 h-7 text-blue-600" />
                    <div>
                      <h3 className="font-semibold text-base">
                        Import Status: {jobStatus.status}
                      </h3>
                      <p className="text-xs text-slate-600 dark:text-slate-300">
                        Processed {jobStatus.processed_rows} / {jobStatus.total_rows} rows — Imported{" "}
                        {jobStatus.imported_rows} leads
                      </p>
                    </div>
                  </div>
                  <div className="w-full h-2.5 bg-blue-100 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-blue-600 transition-all"
                      style={{
                        width: `${Math.min(
                          100,
                          Math.round(
                            ((jobStatus.processed_rows || 0) / Math.max(1, jobStatus.total_rows || 1)) * 100
                          )
                        )}%`,
                      }}
                    />
                  </div>
                  {jobStatus.has_error_report && batchId && (
                    <button
                      onClick={() =>
                        downloadWithAuth(`/imports/${batchId}/download-errors`, "import_errors.csv")
                      }
                      className="px-4 py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs font-semibold flex items-center gap-2"
                    >
                      <Download className="w-4 h-4 text-blue-600" /> Download Error / Skipped Rows CSV
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="px-6 py-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between bg-slate-50/70 dark:bg-slate-950/40">
          <button
            onClick={() => (step > 1 && !jobStatus ? setStep((step - 1) as any) : onClose())}
            className="px-4 py-2 rounded-xl border border-slate-300 dark:border-slate-700 text-sm font-medium"
          >
            {jobStatus ? "Close" : step > 1 ? "Back" : "Cancel"}
          </button>

          {step === 2 && (
            <button
              onClick={handlePreview}
              disabled={busy}
              className="px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold"
            >
              {busy ? "Validating..." : "Validate & Preview"}
            </button>
          )}
          {step === 3 && (
            <button
              onClick={() => setStep(4)}
              className="px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold"
            >
              Continue to Assignment
            </button>
          )}
          {step === 4 && !jobStatus && (
            <button
              onClick={handleExecuteImport}
              disabled={busy}
              className="px-5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold"
            >
              {busy ? "Importing..." : "Start Import"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
