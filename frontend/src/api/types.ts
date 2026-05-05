export type ContentType = 'novel_text' | 'audio' | 'image_set' | 'external_link'

export interface Novel {
  id: number
  title: string
  source_site: string
  source_url: string
  category: string
  cover_image: string | null
  description: string | null
  author: string | null
  status: string
  total_chapters: number
  created_at: string
  updated_at: string
}

export interface Chapter {
  id: number
  novel_id: number | null
  title: string
  content_type: ContentType
  source_url: string
  source_id: string
  content: string | null
  audio_url: string | null
  audio_local_path: string | null
  images: string[] | null
  image_local_paths: string[]
  external_links: string[] | null
  chapter_order: number
  word_count: number | null
  published_at: string | null
  crawled_at: string
}

export interface CrawlTask {
  id: number
  source_site: string
  task_type: string
  status: string
  total_items: number
  success_count: number
  fail_count: number
  started_at: string | null
  completed_at: string | null
  error_log: string | null
}

export interface Stats {
  total_novels: number
  total_chapters: number
  total_audio: number
  total_image_sets: number
  recent_chapters: { date: string; count: number }[]
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}
