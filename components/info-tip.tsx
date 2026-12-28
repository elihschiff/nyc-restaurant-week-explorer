"use client";

import { Info } from "lucide-react";
import { useId, type ReactNode } from "react";

/** A small "where this comes from" popup. The browser closes it on Escape or a tap outside. */
export default function InfoTip({
  label,
  text,
  children,
}: {
  label: string;
  /** Words to show beside the icon, where the icon alone could be missed. */
  text?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <>
      <button type="button" className={text ? "info-tip info-tip-text" : "info-tip"} popoverTarget={id} aria-label={label} title={label}>
        {text} <Info size={16} />
      </button>
      <div id={id} popover="auto" className="info-pop" role="note">
        <strong>{label}</strong>
        {children}
      </div>
    </>
  );
}
