import { useParams } from 'react-router-dom'
import { FileText, ChevronLeft, Download } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type { Novel, ContentType } from '../api/types'
import Loading from '../components/Loading'
import ErrorMsg from '../components/ErrorMsg'

interface ChapterSummary {
  id: number
  title: string
  content_type: ContentType
  source_url: string
  chapter_order: number
  published_at: string | null
}

interface NovelDetailResponse extends Novel {
  chapters: ChapterSummary[]
}

const contentTypeLabel: Record<ContentType, string> = {
  novel_text: '文本章节',
  audio: '音频',
  image_set: '图集',
  external_link: '外部链接',
}

const novelStatusLabel: Record<string, string> = {
  ongoing: '连载中',
  completed: '已完结',
}

function fetchNovel(id: string) {
  return apiClient.get<NovelDetailResponse>(`/novels/${id}`).then((res) => res.data)
}

export default function NovelDetail() {
  const { id } = useParams<{ id: string }>()
  const { data, loading, error } = useApi(() => fetchNovel(id || '0'), [id])

  if (loading) return <Loading />
  if (error) return <ErrorMsg message={error} />
  if (!data) return <ErrorMsg message="暂无数据" />

  const novel = data
  const chapters = [...data.chapters].sort((a, b) => (a.chapter_order - b.chapter_order) || (a.id - b.id))

  return (
    <div className="space-y-6">
      <Link to="/novels" className="inline-flex items-center gap-1 text-sm text-text-secondary hover:text-text-primary">
        <ChevronLeft className="w-4 h-4" /> 返回小说列表
      </Link>

      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl p-6 space-y-4">
        <div className="flex flex-col md:flex-row gap-6">
          {novel.cover_image ? (
            <img src={novel.cover_image} alt={novel.title} className="w-32 h-44 object-cover rounded-md bg-bg-tertiary" />
          ) : (
            <div className="w-32 h-44 rounded-md bg-bg-tertiary flex items-center justify-center text-text-secondary">
              暂无封面
            </div>
          )}
          <div className="flex-1 space-y-2">
            <h1 className="text-2xl font-bold">{novel.title}</h1>
            {novel.author && <p className="text-text-secondary">作者：{novel.author}</p>}
            <div className="flex flex-wrap gap-2 text-xs">
              <span className="px-2 py-1 rounded bg-bg-tertiary text-text-secondary">{novel.source_site}</span>
              <span className="px-2 py-1 rounded bg-bg-tertiary text-text-secondary">{novel.category}</span>
              <span className={`px-2 py-1 rounded ${novel.status === 'completed' ? 'bg-success/10 text-success' : 'bg-warning/10 text-warning'}`}>
                {novelStatusLabel[novel.status] || novel.status}
              </span>
            </div>
            {novel.description && <p className="text-sm text-text-secondary leading-relaxed">{novel.description}</p>}
          </div>
        </div>
      </div>

      <div className="space-y-3">
        <h2 className="text-lg font-semibold">章节列表（{chapters.length}）</h2>
        <div className="bg-bg-secondary border border-bg-tertiary rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-bg-tertiary text-text-secondary">
                  <th className="text-left px-4 py-3 font-medium">序号</th>
                  <th className="text-left px-4 py-3 font-medium">标题</th>
                  <th className="text-left px-4 py-3 font-medium">类型</th>
                  <th className="text-left px-4 py-3 font-medium">发布时间</th>
                  <th className="text-left px-4 py-3 font-medium">操作</th>
                </tr>
              </thead>
              <tbody>
                {chapters.map((ch, idx) => (
                  <tr key={ch.id} className="border-b border-bg-tertiary/50 hover:bg-bg-tertiary/40 transition-colors">
                    <td className="px-4 py-3 text-text-secondary">{idx + 1}</td>
                    <td className="px-4 py-3 font-medium">{ch.title}</td>
                    <td className="px-4 py-3">
                      <span className="inline-flex items-center gap-1 text-text-secondary">
                        <FileText className="w-4 h-4" />
                        {contentTypeLabel[ch.content_type]}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-text-secondary whitespace-nowrap">
                      {ch.published_at ? new Date(ch.published_at).toLocaleDateString() : '-'}
                    </td>
                    <td className="px-4 py-3">
                      {ch.content_type === 'novel_text' ? (
                        <Link to={`/chapters/${ch.id}`} className="text-accent hover:text-accent-hover text-sm font-medium">
                          阅读
                        </Link>
                      ) : (
                        <a
                          href={ch.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-warning hover:underline text-sm font-medium"
                        >
                          <Download className="w-3 h-3" /> 打开来源
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
                {chapters.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-text-secondary">暂无章节</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  )
}
