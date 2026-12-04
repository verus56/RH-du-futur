const HEIGHTS = [10, 18, 26, 16, 22, 12];

/**
 * Indicateur de parole : barres animées pendant la lecture de la question. À l'arrêt (ou si le
 * mouvement est réduit) les barres restent un tracé fixe ; le sens est porté par le texte voisin.
 */
export default function Waveform({ active }: { active: boolean }) {
  return (
    <span aria-hidden="true" className="flex h-7 items-center gap-[3px]">
      {HEIGHTS.map((h, i) => (
        <span
          key={i}
          style={{ height: h, animationDelay: `${i * 110}ms` }}
          className={`w-[3px] origin-center rounded-full ${
            active ? "animate-wave bg-ink" : "bg-line-strong"
          }`}
        />
      ))}
    </span>
  );
}
