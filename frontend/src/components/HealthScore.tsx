import { healthScoreBand } from './severity'

export function HealthScore({ score }: { score: number }) {
  const band = healthScoreBand(score)
  return (
    <div className="flex items-center gap-4" data-testid="health-score">
      <div
        className={`flex h-24 w-24 shrink-0 items-center justify-center rounded-full border-4 text-3xl font-bold ${band.classes} ${
          score < 40
            ? 'border-red-500'
            : score <= 75
              ? 'border-amber-500'
              : 'border-emerald-500'
        }`}
        data-testid="health-score-value"
        data-score={score}
      >
        {score}
      </div>
      <div>
        <div className={`text-sm font-semibold uppercase tracking-wide ${band.classes}`}>
          {band.label}
        </div>
        <div className="text-sm text-slate-500 dark:text-slate-400">Health score out of 100</div>
      </div>
    </div>
  )
}
