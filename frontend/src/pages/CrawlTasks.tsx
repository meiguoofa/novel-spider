import { useMemo, useState } from 'react'
import { Play, RefreshCw, CheckCircle2, XCircle, Clock, Loader2, AlertCircle, Download } from 'lucide-react'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type {
  CrawlTask,
  ExportFileResponse,
  PaginatedResponse,
  ResolveTargetResponse,
} from '../api/types'
import Loading from '../components/Loading'
import ErrorMsg from '../components/ErrorMsg'

function fetchTasks() {
  return apiClient.get<PaginatedResponse<CrawlTask>>('/crawl/tasks?page=1&page_size=50').then((res) => res.data)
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

const statusLabels: Record<string, string> = {
  pending: '待处理',
  running: '执行中',
  completed: '已完成',
  failed: '失败',
}

const taskTypeLabels: Record<string, string> = {
  full: '全量爬取',
}

export default function CrawlTasks() {
  const { data, loading, error, refetch } = useApi(fetchTasks)
  const [targetUrl, setTargetUrl] = useState('https://mingxx.cc/go/')
  const [resolved, setResolved] = useState<ResolveTargetResponse | null>(null)
  const [selectedNovel, setSelectedNovel] = useState('')
  const [resolving, setResolving] = useState(false)
  const [starting, setStarting] = useState(false)
  const [opError, setOpError] = useState<string | null>(null)
  const [exportMap, setExportMap] = useState<Record<number, ExportFileResponse>>({})
  const [checkingExport, setCheckingExport] = useState<number | null>(null)

  const items = data?.items || []

  const canStart = useMemo(() => {
    if (!resolved) return false
    if (resolved.mode === 'direct') return true
    return selectedNovel.trim().length > 0
  }, [resolved, selectedNovel])

  const handleResolve = async () => {
    setResolving(true)
    setOpError(null)
    setResolved(null)
    setSelectedNovel('')

    try {
      const payload = { target_url: targetUrl, max_pages: 8 }
      const res = await apiClient.post<ResolveTargetResponse>('/crawl/resolve-target', payload)
      setResolved(res.data)
      if (res.data.mode === 'direct' && res.data.novel_title) {
        setSelectedNovel(res.data.novel_title)
      }
    } catch (e) {
      setOpError(e instanceof Error ? e.message : String(e))
    } finally {
      setResolving(false)
    }
  }

  const handleStart = async () => {
    if (!resolved) return
    setStarting(true)
    setOpError(null)

    try {
      await apiClient.post('/crawl/start', {
        source_site: 'auto',
        task_type: 'full',
        max_pages: 30,
        target_url: resolved.normalized_url,
        selected_novel: resolved.mode === 'direct' ? resolved.novel_title : selectedNovel,
      })
      refetch()
    } catch (e) {
      setOpError(e instanceof Error ? e.message : String(e))
    } finally {
      setStarting(false)
    }
  }

  const checkExport = async (taskId: number) => {
    setCheckingExport(taskId)
    try {
      const res = await apiClient.get<ExportFileResponse>(`/crawl/tasks/${taskId}/export`)
      setExportMap((prev) => ({ ...prev, [taskId]: res.data }))
    } catch {
      setExportMap((prev) => ({ ...prev, [taskId]: { task_id: taskId, available: false, file_name: null, file_size: null, download_url: null } }))
    } finally {
      setCheckingExport(null)
    }
  }

  const buildDownloadLink = (downloadUrl: string) => {
    const base = String(apiClient.defaults.baseURL || '')
    const origin = base.replace(/\/api\/?$/, '')
    return `${origin}${downloadUrl}`
  }

  if (loading) return <Loading />
  if (error) return <ErrorMsg message={error} />

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">爬取任务</h1>

      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl p-5 space-y-4">
        <h2 className="text-lg font-semibold">目标爬取（自动识别站点）</h2>
        <div className="space-y-2">
          <label className="text-sm text-text-secondary">目标网址</label>
          <input
            value={targetUrl}
            onChange={(e) => setTargetUrl(e.target.value)}
            placeholder="例如：https://mingxx.cc/go/?p=1403 或 https://mingxx.cc/go/"
            className="w-full px-3 py-2 bg-bg-primary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
          />
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleResolve}
            disabled={resolving || !targetUrl.trim()}
            className="inline-flex items-center gap-2 px-4 py-2 bg-bg-tertiary hover:bg-slate-600 disabled:opacity-50 rounded-md text-sm font-medium transition-colors"
          >
            {resolving ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
            解析目标
          </button>

          <button
            onClick={handleStart}
            disabled={starting || !canStart}
            className="inline-flex items-center gap-2 px-4 py-2 bg-accent hover:bg-accent-hover disabled:opacity-50 text-white rounded-md text-sm font-medium transition-colors"
          >
            {starting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
            开始爬取
          </button>
        </div>

        {resolved && (
          <div className="rounded-md border border-bg-tertiary p-3 space-y-2 text-sm">
            <p className="text-text-secondary">解析模式：<span className="text-text-primary">{resolved.mode === 'direct' ? '直达小说' : '候选选择'}</span></p>
            {resolved.mode === 'direct' && (
              <p className="text-text-secondary">识别到小说：<span className="text-text-primary">{resolved.novel_title}</span></p>
            )}
            {resolved.mode === 'select' && (
              <div className="space-y-2">
                <label className="text-text-secondary">选择小说</label>
                <select
                  value={selectedNovel}
                  onChange={(e) => setSelectedNovel(e.target.value)}
                  className="w-full px-3 py-2 bg-bg-primary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
                >
                  <option value="">请选择小说...</option>
                  {resolved.candidates.map((item) => (
                    <option key={item.novel_title} value={item.novel_title}>
                      {item.novel_title}（命中章节：{item.chapter_hits}）
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        )}
      </div>

      {opError && (
        <div className="flex items-center gap-2 text-danger text-sm bg-danger/10 px-4 py-3 rounded-md">
          <AlertCircle className="w-4 h-4" />
          {opError}
        </div>
      )}

      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-bg-tertiary text-text-secondary">
                <th className="text-left px-4 py-3 font-medium">ID</th>
                <th className="text-left px-4 py-3 font-medium">站点</th>
                <th className="text-left px-4 py-3 font-medium">任务类型</th>
                <th className="text-left px-4 py-3 font-medium">状态</th>
                <th className="text-left px-4 py-3 font-medium">进度</th>
                <th className="text-left px-4 py-3 font-medium">导出</th>
              </tr>
            </thead>
            <tbody>
              {items.map((task) => {
                const progress = task.total_items > 0 ? Math.round(((task.success_count + task.fail_count) / task.total_items) * 100) : 0
                const exportInfo = exportMap[task.id]
                return (
                  <tr key={task.id} className="border-b border-bg-tertiary/50 hover:bg-bg-tertiary/40 transition-colors">
                    <td className="px-4 py-3 text-text-secondary">#{task.id}</td>
                    <td className="px-4 py-3 font-medium">{task.source_site}</td>
                    <td className="px-4 py-3">{taskTypeLabels[task.task_type] || task.task_type}</td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-xs font-medium ${statusStyles[task.status] || 'bg-bg-tertiary text-text-secondary'}`}>
                        {statusIcons[task.status] || null}
                        {statusLabels[task.status] || task.status}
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
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => checkExport(task.id)}
                          disabled={checkingExport === task.id}
                          className="text-xs px-2 py-1 border border-bg-tertiary rounded hover:bg-bg-tertiary disabled:opacity-50"
                        >
                          {checkingExport === task.id ? '检查中...' : '检查'}
                        </button>
                        {exportInfo?.available && exportInfo.download_url && (
                          <a
                            href={buildDownloadLink(exportInfo.download_url)}
                            className="inline-flex items-center gap-1 text-accent text-xs hover:underline"
                          >
                            <Download className="w-3 h-3" />
                            下载
                          </a>
                        )}
                      </div>
                    </td>
                  </tr>
                )
              })}
              {items.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-text-secondary">暂无任务</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
