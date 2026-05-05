import { BookOpen, FileText, Headphones, Image } from 'lucide-react'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type { Stats } from '../api/types'
import StatCard from '../components/StatCard'
import RecentChart from '../components/RecentChart'
import Loading from '../components/Loading'
import ErrorMsg from '../components/ErrorMsg'

function fetchStats() {
  return apiClient.get<Stats>('/stats').then((res) => res.data)
}

export default function Dashboard() {
  const { data, loading, error } = useApi(fetchStats)

  if (loading) return <Loading />
  if (error) return <ErrorMsg message={error} />
  if (!data) return <ErrorMsg message="No data" />

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Dashboard</h1>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard title="Total Novels" value={data.total_novels} icon={BookOpen} color="text-accent" />
        <StatCard title="Total Chapters" value={data.total_chapters} icon={FileText} color="text-success" />
        <StatCard title="Audio" value={data.total_audio} icon={Headphones} color="text-warning" />
        <StatCard title="Image Sets" value={data.total_image_sets} icon={Image} color="text-danger" />
      </div>
      <RecentChart data={data.recent_chapters} />
    </div>
  )
}
