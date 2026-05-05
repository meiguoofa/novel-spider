import { BrowserRouter, Routes, Route } from 'react-router-dom'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import ContentList from './pages/ContentList'
import NovelList from './pages/NovelList'
import NovelDetail from './pages/NovelDetail'
import CrawlTasks from './pages/CrawlTasks'
import Settings from './pages/Settings'
import ChapterDetail from './pages/ChapterDetail'

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/content" element={<ContentList />} />
          <Route path="/novels" element={<NovelList />} />
          <Route path="/novels/:id" element={<NovelDetail />} />
          <Route path="/chapters/:id" element={<ChapterDetail />} />
          <Route path="/tasks" element={<CrawlTasks />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}

export default App
