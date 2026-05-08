import { useState, useMemo } from 'react'
import { Search, Filter, ChevronLeft, ChevronRight, ExternalLink } from 'lucide-react'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type { Chapter, PaginatedResponse, ContentType } from '../api/types'
import Loading from '../components/Loading'
import ErrorMsg from '../components/ErrorMsg'

const PAGE_SIZE = 20

const typeLabels: Record<ContentType, string> = {
  novel_text: '文本章节',
  audio: '音频',
  image_set: '图集',
  external_link: '外部链接',
}

const typeStyles: Record<ContentType, string> = {
  novel_text: 'bg-accent/10 text-accent',
  audio: 'bg-warning/10 text-warning',
  image_set: 'bg-danger/10 text-danger',
  external_link: 'bg-success/10 text-success',
}

function fetchChapters() {
  return apiClient.get<PaginatedResponse<Chapter>>('/chapters?page=1&page_size=9999').then((res) => res.data)
}

export default function ContentList() {
  const { data, loading, error } = useApi(fetchChapters)
  const [search, setSearch] = useState('')
  const [filterType, setFilterType] = useState<string>('all')
  const [page, setPage] = useState(1)

  const items = data?.items || []

  const filtered = useMemo(() => {
    return items.filter((item) => {
      const matchesSearch = item.title.toLowerCase().includes(search.toLowerCase())
      const matchesType = filterType === 'all' || item.content_type === filterType
      return matchesSearch && matchesType
    })
  }, [items, search, filterType])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const paginated = filtered.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)

  if (loading) return <Loading />
  if (error) return <ErrorMsg message={error} />

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">内容列表</h1>
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-text-secondary" />
          <input
            type="text"
            placeholder="搜索章节标题..."
            value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1) }}
            className="w-full pl-9 pr-3 py-2 bg-bg-secondary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
          />
        </div>
        <div className="relative">
          <Filter className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-text-secondary" />
          <select
            value={filterType}
            onChange={(e) => { setFilterType(e.target.value); setPage(1) }}
            className="pl-9 pr-3 py-2 bg-bg-secondary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent appearance-none"
          >
            <option value="all">全部类型</option>
            <option value="novel_text">文本章节</option>
            <option value="audio">音频</option>
            <option value="image_set">图集</option>
            <option value="external_link">外部链接</option>
          </select>
        </div>
      </div>

      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-bg-tertiary text-text-secondary">
                <th className="text-left px-4 py-3 font-medium">标题</th>
                <th className="text-left px-4 py-3 font-medium">类型</th>
                <th className="text-left px-4 py-3 font-medium">来源地址</th>
                <th className="text-left px-4 py-3 font-medium">抓取日期</th>
                <th className="text-left px-4 py-3 font-medium">操作</th>
              </tr>
            </thead>
            <tbody>
              {paginated.map((item) => (
                <tr key={item.id} className="border-b border-bg-tertiary/50 hover:bg-bg-tertiary/40 transition-colors">
                  <td className="px-4 py-3 font-medium max-w-xs truncate" title={item.title}>{item.title}</td>
                  <td className="px-4 py-3">
                    <span className={`inline-block px-2 py-0.5 rounded text-xs font-medium ${typeStyles[item.content_type]}`}>
                      {typeLabels[item.content_type]}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-text-secondary">{item.source_url}</td>
                  <td className="px-4 py-3 text-text-secondary whitespace-nowrap">{new Date(item.crawled_at).toLocaleDateString()}</td>
                  <td className="px-4 py-3">
                    <a
                      href={item.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-accent hover:text-accent-hover"
                      title="打开来源页面"
                    >
                      <ExternalLink className="w-4 h-4" />
                    </a>
                  </td>
                </tr>
              ))}
              {paginated.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-text-secondary">未找到匹配内容</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="flex items-center justify-between">
        <p className="text-sm text-text-secondary">
          显示 {(filtered.length === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1)} - {Math.min(currentPage * PAGE_SIZE, filtered.length)} / 共 {filtered.length} 条
        </p>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={currentPage === 1}
            className="p-2 rounded-md border border-bg-tertiary hover:bg-bg-tertiary disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <span className="text-sm text-text-secondary">
            第 {currentPage} / {totalPages} 页
          </span>
          <button
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            disabled={currentPage === totalPages}
            className="p-2 rounded-md border border-bg-tertiary hover:bg-bg-tertiary disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  )
}
