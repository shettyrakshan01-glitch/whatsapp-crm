"use client";

import React from "react";

interface SeriesPoint {
  date: string;
  primary: number;
  secondary?: number;
}

export function WeeklyBarChart({
  data,
  primaryLabel = "Total",
  secondaryLabel = "Connected",
}: {
  data: SeriesPoint[];
  primaryLabel?: string;
  secondaryLabel?: string;
}) {
  const maxVal = Math.max(
    1,
    ...data.map((d) => Math.max(d.primary, d.secondary || 0))
  );

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-4 text-xs">
        <span className="inline-flex items-center gap-1.5 font-medium text-slate-600 dark:text-slate-300">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#2563EB]" /> {primaryLabel}
        </span>
        {secondaryLabel && (
          <span className="inline-flex items-center gap-1.5 font-medium text-slate-600 dark:text-slate-300">
            <span className="w-2.5 h-2.5 rounded-sm bg-[#93C5FD]" /> {secondaryLabel}
          </span>
        )}
      </div>

      <div className="h-44 flex items-end gap-2 pt-4 border-b border-slate-200 dark:border-slate-800 pb-2">
        {data.map((pt) => {
          const h1 = Math.max(4, Math.round((pt.primary / maxVal) * 130));
          const h2 =
            pt.secondary !== undefined
              ? Math.max(4, Math.round((pt.secondary / maxVal) * 130))
              : 0;
          return (
            <div
              key={pt.date}
              className="flex-1 flex flex-col items-center gap-1 group"
              title={`${pt.date}: ${primaryLabel} ${pt.primary}${
                pt.secondary !== undefined ? `, ${secondaryLabel} ${pt.secondary}` : ""
              }`}
            >
              <div className="w-full flex items-end justify-center gap-1 h-36">
                <div
                  className="w-3 sm:w-4 rounded-t-md bg-[#2563EB] transition-all group-hover:bg-blue-700"
                  style={{ height: `${h1}px` }}
                />
                {pt.secondary !== undefined && (
                  <div
                    className="w-3 sm:w-4 rounded-t-md bg-[#93C5FD] transition-all"
                    style={{ height: `${h2}px` }}
                  />
                )}
              </div>
              <span className="text-[10px] text-slate-400 truncate max-w-full">
                {pt.date}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
