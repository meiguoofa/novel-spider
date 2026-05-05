import type { LucideIcon } from 'lucide-react'

interface StatCardProps {
  title: string
  value: number
  icon: LucideIcon
  color?: string
}

export default function StatCard({ title, value, icon: Icon, color = 'text-accent' }: StatCardProps) {
  return (
    <div className="bg-bg-secondary border border-bg-tertiary rounded-xl p-5 flex items-center gap-4">
      <div className={`p-3 rounded-lg bg-bg-tertiary ${color}`}>
        <Icon className="w-6 h-6" />
      </div>
      <div>
        <p className="text-sm text-text-secondary">{title}</p>
        <p className="text-2xl font-bold">{value.toLocaleString()}</p>
      </div>
    </div>
  )
}
