import { useParams, Link } from 'react-router-dom'
import { ChevronLeft, Loader2, AlertCircle } from 'lucide-react'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type { Chapter } from '../api/types'

interface ChapterContentResponse {
  id: number
  title: string
  content: string
  word_count: number | null
}

function fetchChapter(id: string) {
  return apiClient.get<Chapter>(`/chapters/${id}`).then((res) => res.data)
}

function fetchContent(id: string) {
  return apiClient.get<ChapterContentResponse>(`/chapters/${id}/content`).then((res) => res.data)
}

export default function ChapterDetail() {
  const { id } = useParams<{ id: string }>()
  const { data: chapter, loading: cLoading, error: cError } = useApi(() => fetchChapter(id || '0'), [id])
  const { data: contentPayload, loading: ctLoading, error: ctError } = useApi(() => fetchContent(id || '0'), [id])

  if (cLoading || ctLoading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="w-8 h-8 animate-spin text-accent" />
      </div>
    )
  }

  if (cError || ctError) {
    return (
      <div className="flex items-center gap-2 py-8 text-danger">
        <AlertCircle className="w-5 h-5" />
        <span>{cError || ctError}</span>
      </div>
    )
  }

  if (!chapter) return null

  return (
    <div className="max-w-3xl mx-auto space-y-4">
      <Link to={`/novels/${chapter.novel_id}`} className="inline-flex items-center gap-1 text-sm text-text-secondary hover:text-text-primary">
        <ChevronLeft className="w-4 h-4" /> 返回小说详情
      </Link>
      <h1 className="text-2xl font-bold">{chapter.title}</h1>
      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl p-6">
        <div className="prose prose-invert max-w-none whitespace-pre-wrap text-text-primary leading-relaxed">
          {contentPayload?.content || chapter.content || '暂无内容'}
        </div>
      </div>
    </div>
  )
}
