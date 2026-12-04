"use client";

import { useRef, type KeyboardEvent, type ReactNode } from "react";

export interface TabDef<T extends string> {
  id: T;
  label: string;
}

/**
 * Onglets accessibles (motif WAI-ARIA) : flèches gauche/droite, Début/Fin, tabindex itinérant.
 * Le panneau est fourni par l'appelant via `renderPanel` pour garder un seul panneau monté.
 */
export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
  idBase,
  label,
  children,
}: {
  tabs: TabDef<T>[];
  value: T;
  onChange: (v: T) => void;
  idBase: string;
  label: string;
  children: ReactNode;
}) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  function onKey(e: KeyboardEvent, i: number) {
    let next = i;
    if (e.key === "ArrowRight") next = (i + 1) % tabs.length;
    else if (e.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    else return;
    e.preventDefault();
    onChange(tabs[next].id);
    refs.current[tabs[next].id]?.focus();
  }

  return (
    <div>
      <div role="tablist" aria-label={label} className="flex gap-1 border-b-2 border-ink">
        {tabs.map((t, i) => {
          const actif = t.id === value;
          return (
            <button
              key={t.id}
              ref={(el) => {
                refs.current[t.id] = el;
              }}
              type="button"
              role="tab"
              id={`${idBase}-tab-${t.id}`}
              aria-selected={actif}
              aria-controls={`${idBase}-panel`}
              tabIndex={actif ? 0 : -1}
              onClick={() => onChange(t.id)}
              onKeyDown={(e) => onKey(e, i)}
              className={`min-h-touch rounded-t border border-b-0 px-4 text-small font-semibold transition-colors ${
                actif
                  ? "border-ink bg-ink text-ink-inverse"
                  : "border-line bg-sunken text-ink-soft hover:bg-surface"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>
      <div
        role="tabpanel"
        id={`${idBase}-panel`}
        aria-labelledby={`${idBase}-tab-${value}`}
        tabIndex={0}
        className="rounded-b border border-t-0 border-line bg-surface"
      >
        {children}
      </div>
    </div>
  );
}
