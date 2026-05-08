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
  if (!data) return <ErrorMsg message="暂无数据" />

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">仪表盘</h1>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard title="小说总数" value={data.total_novels} icon={BookOpen} color="text-accent" />
        <StatCard title="章节总数" value={data.total_chapters} icon={FileText} color="text-success" />
        <StatCard title="音频条目" value={data.audio_count} icon={Headphones} color="text-warning" />
        <StatCard title="图集条目" value={data.image_set_count} icon={Image} color="text-danger" />
      </div>
      <RecentChart data={data.recent_chapters} />
    </div>
  )
}
