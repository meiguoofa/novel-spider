import { useState } from 'react'
import { Play, RefreshCw, CheckCircle2, XCircle, Clock, Loader2, AlertCircle } from 'lucide-react'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type { CrawlTask } from '../api/types'
import Loading from '../components/Loading'
import ErrorMsg from '../components/ErrorMsg'

function fetchTasks() {
  return apiClient.get<CrawlTask[]>('/crawl/tasks').then((res) => res.data)
}

const statusIcons: Record<string, React.ReactNode> = {
  pending: <Clock className="w-4 h-4 text-text-secondary" />,
  running: <Loader2 className="w-4 h-4 text-accent animate-spin" />,
  completed: <CheckCircle2 className="w-4 h-4 text-success" />,
  failed: <XCircle className="w-4 h-4 text-danger" />,
}

const statusStyles: Record<string, string> = {
  pending: 'bg-bg-tertiary text-text-secondary',
  running: 'bg-accent/10 text-accent',
  completed: 'bg-success/10 text-success',
  failed: 'bg-danger/10 text-danger',
}

export default function CrawlTasks() {
  const { data, loading, error, refetch } = useApi(fetchTasks)
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)

  const handleStart = async (site: string, type: string) => {
    setStarting(true)
    setStartError(null)
    try {
      await apiClient.post('/crawl/start', { source_site: site, task_type: type })
      refetch()
    } catch (e) {
      setStartError(e instanceof Error ? e.message : String(e))
    } finally {
      setStarting(false)
    }
  }

  if (loading) return <Loading />
  if (error) return <ErrorMsg message={error} />

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <h1 className="text-2xl font-bold">Crawl Tasks</h1>
        <div className="flex items-center gap-2">
          <button
            onClick={() => handleStart('mingxx', 'incremental')}
            disabled={starting}
            className="inline-flex items-center gap-2 px-4 py-2 bg-accent hover:bg-accent-hover disabled:opacity-50 text-white rounded-md text-sm font-medium transition-colors"
          >
            {starting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
            Start Incremental
          </button>
          <button
            onClick={() => handleStart('mingxx', 'full')}
            disabled={starting}
            className="inline-flex items-center gap-2 px-4 py-2 bg-bg-secondary border border-bg-tertiary hover:bg-bg-tertiary disabled:opacity-50 rounded-md text-sm font-medium transition-colors"
          >
            {starting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
            Start Full
          </button>
          <button
            onClick={refetch}
            className="p-2 rounded-md border border-bg-tertiary hover:bg-bg-tertiary transition-colors"
            title="Refresh"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
      </div>

      {startError && (
        <div className="flex items-center gap-2 text-danger text-sm bg-danger/10 px-4 py-3 rounded-md">
          <AlertCircle className="w-4 h-4" />
          {startError}
        </div>
      )}

      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-bg-tertiary text-text-secondary">
                <th className="text-left px-4 py-3 font-medium">ID</th>
                <th className="text-left px-4 py-3 font-medium">Site</th>
                <th className="text-left px-4 py-3 font-medium">Type</th>
                <th className="text-left px-4 py-3 font-medium">Status</th>
                <th className="text-left px-4 py-3 font-medium">Progress</th>
                <th className="text-left px-4 py-3 font-medium">Started</th>
                <th className="text-left px-4 py-3 font-medium">Completed</th>
              </tr>
            </thead>
            <tbody>
              {(data || []).map((task) => {
                const progress = task.total_items > 0 ? Math.round(((task.success_count + task.fail_count) / task.total_items) * 100) : 0
                return (
                  <tr key={task.id} className="border-b border-bg-tertiary/50 hover:bg-bg-tertiary/40 transition-colors">
                    <td className="px-4 py-3 text-text-secondary">#{task.id}</td>
                    <td className="px-4 py-3 font-medium">{task.source_site}</td>
                    <td className="px-4 py-3 capitalize">{task.task_type}</td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-xs font-medium ${statusStyles[task.status] || 'bg-bg-tertiary text-text-secondary'}`}>
                        {statusIcons[task.status] || null}
                        {task.status}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <div className="w-24 h-2 bg-bg-tertiary rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full ${task.status === 'failed' ? 'bg-danger' : task.status === 'completed' ? 'bg-success' : 'bg-accent'}`}
                            style={{ width: `${progress}%` }}
                          />
                        </div>
                        <span className="text-xs text-text-secondary">
                          {task.success_count}/{task.total_items}
                          {task.fail_count > 0 && <span className="text-danger ml-1">({task.fail_count} fail)</span>}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-text-secondary whitespace-nowrap">
                      {task.started_at ? new Date(task.started_at).toLocaleString() : '-'}
                    </td>
                    <td className="px-4 py-3 text-text-secondary whitespace-nowrap">
                      {task.completed_at ? new Date(task.completed_at).toLocaleString() : '-'}
                    </td>
                  </tr>
                )
              })}
              {(data || []).length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-text-secondary">No tasks yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
