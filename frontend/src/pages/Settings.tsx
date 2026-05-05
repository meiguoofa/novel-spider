import { useState } from 'react'
import { Save, AlertCircle, CheckCircle2 } from 'lucide-react'

interface CrawlConfig {
  user_agent: string
  request_interval_min: number
  request_interval_max: number
  cookie_pool: string
  download_dir: string
}

const defaultConfig: CrawlConfig = {
  user_agent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
  request_interval_min: 1,
  request_interval_max: 3,
  cookie_pool: '',
  download_dir: './downloads',
}

export default function Settings() {
  const [config, setConfig] = useState<CrawlConfig>(() => {
    try {
      const saved = localStorage.getItem('crawlConfig')
      return saved ? { ...defaultConfig, ...JSON.parse(saved) } : defaultConfig
    } catch {
      return defaultConfig
    }
  })
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)

  const handleChange = (key: keyof CrawlConfig, value: string | number) => {
    setConfig((prev) => ({ ...prev, [key]: value }))
    setSaved(false)
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    await new Promise((resolve) => setTimeout(resolve, 400))
    localStorage.setItem('crawlConfig', JSON.stringify(config))
    setSaving(false)
    setSaved(true)
    setTimeout(() => setSaved(false), 2000)
  }

  return (
    <div className="space-y-6 max-w-2xl">
      <h1 className="text-2xl font-bold">Settings</h1>
      <form onSubmit={handleSubmit} className="bg-bg-secondary border border-bg-tertiary rounded-xl p-6 space-y-5">
        <div className="space-y-1.5">
          <label className="text-sm font-medium">User Agent</label>
          <input
            type="text"
            value={config.user_agent}
            onChange={(e) => handleChange('user_agent', e.target.value)}
            className="w-full px-3 py-2 bg-bg-primary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <label className="text-sm font-medium">Request Interval Min (seconds)</label>
            <input
              type="number"
              min={0}
              step={0.1}
              value={config.request_interval_min}
              onChange={(e) => handleChange('request_interval_min', parseFloat(e.target.value))}
              className="w-full px-3 py-2 bg-bg-primary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-sm font-medium">Request Interval Max (seconds)</label>
            <input
              type="number"
              min={0}
              step={0.1}
              value={config.request_interval_max}
              onChange={(e) => handleChange('request_interval_max', parseFloat(e.target.value))}
              className="w-full px-3 py-2 bg-bg-primary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <label className="text-sm font-medium">Cookie Pool (one per line)</label>
          <textarea
            rows={4}
            value={config.cookie_pool}
            onChange={(e) => handleChange('cookie_pool', e.target.value)}
            placeholder="cookie1=value1; cookie2=value2"
            className="w-full px-3 py-2 bg-bg-primary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
          />
        </div>

        <div className="space-y-1.5">
          <label className="text-sm font-medium">Download Directory</label>
          <input
            type="text"
            value={config.download_dir}
            onChange={(e) => handleChange('download_dir', e.target.value)}
            className="w-full px-3 py-2 bg-bg-primary border border-bg-tertiary rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-accent"
          />
        </div>

        <div className="flex items-center gap-3 pt-2">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 px-4 py-2 bg-accent hover:bg-accent-hover disabled:opacity-50 text-white rounded-md text-sm font-medium transition-colors"
          >
            {saving ? 'Saving...' : <><Save className="w-4 h-4" /> Save Settings</>}
          </button>
          {saved && (
            <span className="inline-flex items-center gap-1 text-success text-sm">
              <CheckCircle2 className="w-4 h-4" /> Saved
            </span>
          )}
        </div>
      </form>

      <div className="bg-bg-secondary/50 border border-bg-tertiary/50 rounded-xl p-4">
        <div className="flex items-start gap-2 text-text-secondary text-sm">
          <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
          <p>
            Settings are stored locally in your browser. In production, these should be persisted to the backend API.
          </p>
        </div>
      </div>
    </div>
  )
}
