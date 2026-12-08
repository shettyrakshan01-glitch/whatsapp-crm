"use client";

import React, { useEffect, useState } from "react";
import { Download, RotateCcw } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch, downloadWithAuth } from "@/lib/api";

export default function ImportsHistoryPage() {
  const { user, refreshCounts } = useAuth();
  const [batches, setBatches] = useState<any[]>([]);

  const load = async () => {
    const res = await apiFetch("/imports");
    setBatches(res);
  };

  useEffect(() => {
    if (user) load();
  }, [user]);

  const handleUndo = async (id: string) => {
    if (!confirm("Undo this import batch and remove all imported leads?")) return;
    await apiFetch(`/imports/${id}/undo`, { method: "POST" });
    await Promise.all([load(), refreshCounts()]);
  };

  return (
    <AppShell onImportCompleted={load}>
      <div className="space-y-5">
        <div>
          <h2 className="text-xl font-bold">Import History</h2>
          <p className="text-xs text-slate-500">
            Track Excel/CSV imports, download original files or error reports, and undo batches
          </p>
        </div>

        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-sm overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 dark:bg-slate-950 text-xs text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-3 text-left">Batch / File</th>
                <th className="px-4 py-3 text-left">Uploaded By</th>
                <th className="px-4 py-3 text-left">Totals</th>
                <th className="px-4 py-3 text-left">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {batches.length === 0 ? (
                <tr>
                  <td colSpan={5} className="p-8 text-center text-xs text-slate-500">
                    No bulk imports yet. Click &quot;Upload Excel&quot; in the top bar to start.
                  </td>
                </tr>
              ) : (
                batches.map((b) => (
                  <tr key={b.id}>
                    <td className="px-4 py-3">
                      <div className="font-semibold">{b.batch_name}</div>
                      <div className="text-xs text-slate-400">
                        {b.original_filename} • {new Date(b.created_at).toLocaleString()}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs">{b.uploaded_by_name}</td>
                    <td className="px-4 py-3 text-xs">
                      Total: <b>{b.total_rows}</b> • Imported: <b className="text-emerald-600">{b.imported_rows}</b> • Dup: {b.duplicate_rows} • Invalid: {b.invalid_rows}
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                          b.status === "COMPLETED"
                            ? "bg-emerald-100 text-emerald-700"
                            : b.status === "UNDONE"
                            ? "bg-slate-200 text-slate-600"
                            : "bg-blue-100 text-blue-700"
                        }`}
                      >
                        {b.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right space-x-2">
                      <button
                        onClick={() => downloadWithAuth(`/imports/${b.id}/download-original`, b.original_filename)}
                        className="px-2.5 py-1 rounded-lg border border-slate-300 text-xs font-medium inline-flex items-center gap-1"
                      >
                        <Download className="w-3 h-3" /> Original
                      </button>
                      {b.has_error_report && (
                        <button
                          onClick={() => downloadWithAuth(`/imports/${b.id}/download-errors`, `${b.batch_name}_errors.csv`)}
                          className="px-2.5 py-1 rounded-lg border border-amber-300 text-amber-700 text-xs font-medium inline-flex items-center gap-1"
                        >
                          <Download className="w-3 h-3" /> Errors CSV
                        </button>
                      )}
                      {user?.role === "ADMIN" && b.status === "COMPLETED" && (
                        <button
                          onClick={() => handleUndo(b.id)}
                          className="px-2.5 py-1 rounded-lg bg-red-50 text-red-600 text-xs font-semibold inline-flex items-center gap-1"
                        >
                          <RotateCcw className="w-3 h-3" /> Undo
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
