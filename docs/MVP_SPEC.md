# novel-spider MVP 需求文档

## 项目目标
爬取 mingxx.cc 和 b.sis.la 的内容，建立统一的内容聚合平台，提供管理后台。

## 数据来源
1. **mingxx.cc/go/** - WordPress 博客
   - URL 模式: `https://mingxx.cc/go/?p={post_id}`
   - 分类: cat=3(有声音频小说), cat=6(美女图册), cat=1(未分类/文本小说)
   - 内容类型: 文本小说章节、音频(MP3)、图片集(JPG)、外部链接
2. **b.sis.la/** - Cloudflare 保护站点（需强反爬）
   - 待补充详细分析

## 数据模型
```python
# 内容类型枚举
class ContentType(str, Enum):
    NOVEL_TEXT = "novel_text"      # 文本小说章节
    AUDIO = "audio"                 # 有声音频
    IMAGE_SET = "image_set"         # 图片集
    EXTERNAL_LINK = "external_link" # 外部链接

# Novel 小说/系列
class Novel:
    id: int
    title: str                      # 书名/系列名
    source_site: str                # mingxx | sis
    source_url: str                 # 原始URL
    category: str                   # 分类
    cover_image: str | None         # 封面图URL
    description: str | None         # 简介
    author: str | None              # 作者
    status: str                     # ongoing | completed
    total_chapters: int
    created_at: datetime
    updated_at: datetime

# Chapter 章节/单篇内容
class Chapter:
    id: int
    novel_id: int | None            # 所属小说（单篇为null）
    title: str                      # 章节标题
    content_type: ContentType
    source_url: str
    source_id: str                  # 原始post_id
    content: str | None             # 文本内容（NOVEL_TEXT）
    audio_url: str | None           # 音频URL（AUDIO）
    audio_local_path: str | None    # 本地存储路径
    images: list[str] | None        # 图片URL列表（IMAGE_SET）
    image_local_paths: list[str]    # 本地图片路径
    external_links: list[str] | None # 外部跳转链接
    chapter_order: int              # 排序
    word_count: int | None
    published_at: datetime | None
    crawled_at: datetime

# CrawlTask 爬取任务
class CrawlTask:
    id: int
    source_site: str
    task_type: str                  # full | incremental | single
    status: str                     # pending | running | completed | failed
    total_items: int
    success_count: int
    fail_count: int
    started_at: datetime | None
    completed_at: datetime | None
    error_log: str | None
```

## API 需求
- `GET /api/novels` - 小说列表（分页、搜索、筛选）
- `GET /api/novels/{id}` - 小说详情（含章节列表）
- `GET /api/chapters/{id}` - 章节详情
- `GET /api/chapters/{id}/content` - 读取文本内容
- `POST /api/crawl/start` - 启动爬取任务
- `GET /api/crawl/tasks` - 任务列表
- `GET /api/crawl/tasks/{id}` - 任务详情
- `GET /api/stats` - 统计面板

## 爬虫需求
1. mingxx.cc 爬虫：
   - 遍历所有分页获取文章列表
   - 解析单页：标题、分类、正文内容/音频/图片/链接
   - 下载音频和图片到本地存储
   - 解析外部跳转链接（links.txt 格式）
2. 反爬措施：
   - User-Agent 轮换
   - 请求间隔 1-3 秒随机
   - Cookie 池（如需登录）
3. 存储：SQLite（MVP）

## 管理后台需求
1. 仪表盘：统计卡片（总小说数、总章节数、音频数、图片集数）
2. 内容列表：表格展示所有内容，支持搜索/筛选/分页
3. 小说详情页：展示章节列表，可阅读文本、播放音频、浏览图片
4. 爬取任务：启动/查看爬取任务状态
5. 系统设置：爬虫参数配置
