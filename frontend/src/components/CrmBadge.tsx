"use client";

import React from "react";

interface CrmBadgeProps {
  system: string;
  recordId: string;
  compact?: boolean;
}

export function CrmBadge({ system, recordId, compact = false }: CrmBadgeProps) {
  const isSf = system.toLowerCase() === "salesforce";
  const isHs = system.toLowerCase() === "hubspot";

  return (
    <span
      className={`inline-flex items-center whitespace-nowrap rounded-full border font-mono font-medium ${
        compact ? "gap-1 px-2 py-0.5 text-[10px]" : "gap-1.5 px-2.5 py-0.5 text-[11px]"
      } ${
        isSf
          ? "border-[#00a1e038] bg-[#00a1e00d] text-[#0277a8]"
          : isHs
          ? "border-[#ff7a5938] bg-[#ff7a590f] text-[#c7492a]"
          : "border-black/10 bg-[#f6f6f6] text-[#16121a]"
      }`}
    >
      {isSf && (
        <img
          src="/assets/salesforce.svg"
          alt="Salesforce"
          className="h-3 w-3 shrink-0"
        />
      )}
      {isHs && (
        <img
          src="/assets/hubspot.svg"
          alt="HubSpot"
          className="h-3 w-3 shrink-0"
        />
      )}
      <span>
        {isSf ? "SF" : isHs ? "HS" : system}:{recordId}
      </span>
    </span>
  );
}
