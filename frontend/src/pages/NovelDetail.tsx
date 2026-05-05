import { useParams } from 'react-router-dom'
import { FileText, Headphones, Image, ExternalLink, ChevronLeft } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type { Novel, Chapter } from '../api/types'
import Loading from '../components/Loading'
import ErrorMsg from '../components/ErrorMsg'

interface NovelDetailResponse {
  novel: Novel
  chapters: Chapter[]
}

function fetchNovel(id: string) {
  return apiClient.get<NovelDetailResponse>(`/novels/${id}`).then((res) => res.data)
}

const typeIcons: Record<string, React.ReactNode> = {
  novel_text: <FileText className="w-4 h-4 text-accent" />,
  audio: <Headphones className="w-4 h-4 text-warning" />,
  image_set: <Image className="w-4 h-4 text-danger" />,
  external_link: <ExternalLink className="w-4 h-4 text-success" />,
}

export default function NovelDetail() {
  const { id } = useParams<{ id: string }>()
  const { data, loading, error } = useApi(() => fetchNovel(id || '0'), [id])

  if (loading) return <Loading />
  if (error) return <ErrorMsg message={error} />
  if (!data) return <ErrorMsg message="No data" />

  const { novel, chapters } = data

  return (
    <div className="space-y-6">
      <Link to="/novels" className="inline-flex items-center gap-1 text-sm text-text-secondary hover:text-text-primary">
        <ChevronLeft className="w-4 h-4" /> Back to Novels
      </Link>

      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl p-6 space-y-4">
        <div className="flex flex-col md:flex-row gap-6">
          {novel.cover_image ? (
            <img src={novel.cover_image} alt={novel.title} className="w-32 h-44 object-cover rounded-md bg-bg-tertiary" />
          ) : (
            <div className="w-32 h-44 rounded-md bg-bg-tertiary flex items-center justify-center text-text-secondary">
              No Cover
            </div>
          )}
          <div className="flex-1 space-y-2">
            <h1 className="text-2xl font-bold">{novel.title}</h1>
            {novel.author && <p className="text-text-secondary">Author: {novel.author}</p>}
            <div className="flex flex-wrap gap-2 text-xs">
              <span className="px-2 py-1 rounded bg-bg-tertiary text-text-secondary">{novel.source_site}</span>
              <span className="px-2 py-1 rounded bg-bg-tertiary text-text-secondary">{novel.category}</span>
              <span className={`px-2 py-1 rounded ${novel.status === 'completed' ? 'bg-success/10 text-success' : 'bg-warning/10 text-warning'}`}>
                {novel.status}
              </span>
            </div>
            {novel.description && <p className="text-sm text-text-secondary leading-relaxed">{novel.description}</p>}
          </div>
        </div>
      </div>

      <div className="space-y-3">
        <h2 className="text-lg font-semibold">Chapters ({chapters.length})</h2>
        <div className="bg-bg-secondary border border-bg-tertiary rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-bg-tertiary text-text-secondary">
                  <th className="text-left px-4 py-3 font-medium">#</th>
                  <th className="text-left px-4 py-3 font-medium">Title</th>
                  <th className="text-left px-4 py-3 font-medium">Type</th>
                  <th className="text-left px-4 py-3 font-medium">Published</th>
                  <th className="text-left px-4 py-3 font-medium">Action</th>
                </tr>
              </thead>
              <tbody>
                {chapters.map((ch, idx) => (
                  <tr key={ch.id} className="border-b border-bg-tertiary/50 hover:bg-bg-tertiary/40 transition-colors">
                    <td className="px-4 py-3 text-text-secondary">{idx + 1}</td>
                    <td className="px-4 py-3 font-medium">{ch.title}</td>
                    <td className="px-4 py-3">{typeIcons[ch.content_type] || <FileText className="w-4 h-4" />}</td>
                    <td className="px-4 py-3 text-text-secondary whitespace-nowrap">
                      {ch.published_at ? new Date(ch.published_at).toLocaleDateString() : '-'}
                    </td>
                    <td className="px-4 py-3">
                      {ch.content_type === 'novel_text' && (
                        <Link to={`/chapters/${ch.id}`} className="text-accent hover:text-accent-hover text-sm font-medium">
                          Read
                        </Link>
                      )}
                      {ch.content_type === 'audio' && ch.audio_url && (
                        <a href={ch.audio_url} target="_blank" rel="noreferrer" className="text-warning hover:underline text-sm font-medium">
                          Play
                        </a>
                      )}
                      {ch.content_type === 'image_set' && ch.images && ch.images.length > 0 && (
                        <a href={ch.images[0]} target="_blank" rel="noreferrer" className="text-danger hover:underline text-sm font-medium">
                          View
                        </a>
                      )}
                      {ch.content_type === 'external_link' && ch.external_links && ch.external_links.length > 0 && (
                        <a href={ch.external_links[0]} target="_blank" rel="noreferrer" className="text-success hover:underline text-sm font-medium">
                          Open
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
                {chapters.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-text-secondary">No chapters found.</td>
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
