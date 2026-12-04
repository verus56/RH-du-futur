/** Gabarit de chargement : réserve la place du contenu (pas de saut de mise en page). */
export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`skeleton ${className}`} />;
}

export function SkeletonCard() {
  return (
    <div aria-hidden="true" className="space-y-3 rounded-lg border border-line bg-surface p-4">
      <Skeleton className="h-3 w-24" />
      <Skeleton className="h-5 w-3/4" />
      <Skeleton className="h-3 w-full" />
      <Skeleton className="h-3 w-5/6" />
    </div>
  );
}

/** Annonce vocale unique du chargement (les gabarits sont masqués aux lecteurs d'écran). */
export function LoadingAnnouncer({ children }: { children: string }) {
  return (
    <p role="status" className="sr-only">
      {children}
    </p>
  );
}
