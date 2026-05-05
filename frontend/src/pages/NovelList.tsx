import { useState, useMemo } from 'react'
import { Search, ChevronLeft, ChevronRight, BookOpen } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useApi } from '../hooks/useApi'
import { apiClient } from '../api/client'
import type { Novel, PaginatedResponse } from '../api/types'
import Loading from '../components/Loading'
import ErrorMsg from '../components/ErrorMsg'

const PAGE_SIZE = 20

function fetchNovels() {
  return apiClient.get<PaginatedResponse<Novel>>('/novels?page=1&page_size=9999').then((res) => res.data)
}

export default function NovelList() {
  const { data, loading, error } = useApi(fetchNovels)
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)

  const items = data?.items || []
  const filtered = useMemo(() => {
    return items.filter((n) => n.title.toLowerCase().includes(search.toLowerCase()))
  }, [items, search])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const paginated = filtered.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)

  if (loading) return <Loading />
  if (error) return <ErrorMsg message={error} />

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold">Novels</h1>
      <div className="relative max-w-md">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-text-secondary" />
        <input
          type="text"
          placeholder="Search novels..."
          value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(1) }}
          className="w-full pl-9 pr-3 py-2 bg-bg-secondary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {paginated.map((novel) => (
          <Link
            key={novel.id}
            to={`/novels/${novel.id}`}
            className="group bg-bg-secondary border border-bg-tertiary rounded-xl p-4 hover:border-accent transition-colors"
          >
            <div className="flex items-start gap-4">
              {novel.cover_image ? (
                <img src={novel.cover_image} alt={novel.title} className="w-16 h-22 object-cover rounded-md bg-bg-tertiary shrink-0" />
              ) : (
                <div className="w-16 h-22 rounded-md bg-bg-tertiary flex items-center justify-center shrink-0">
                  <BookOpen className="w-6 h-6 text-text-secondary" />
                </div>
              )}
              <div className="flex-1 min-w-0">
                <h3 className="font-semibold truncate group-hover:text-accent transition-colors">{novel.title}</h3>
                <p className="text-xs text-text-secondary mt-1">{novel.category}</p>
                <div className="flex items-center gap-2 mt-2">
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-bg-tertiary text-text-secondary">{novel.source_site}</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-bg-tertiary text-text-secondary">{novel.total_chapters} ch</span>
                </div>
              </div>
            </div>
          </Link>
        ))}
        {paginated.length === 0 && (
          <div className="col-span-full py-8 text-center text-text-secondary">No novels found.</div>
        )}
      </div>

      <div className="flex items-center justify-between">
        <p className="text-sm text-text-secondary">
          Showing {filtered.length === 0 ? 0 : (currentPage - 1) * PAGE_SIZE + 1} - {Math.min(currentPage * PAGE_SIZE, filtered.length)} of {filtered.length}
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
            Page {currentPage} of {totalPages}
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
