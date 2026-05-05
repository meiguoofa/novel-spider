interface RecentChartProps {
  data: { date: string; count: number }[]
}

export default function RecentChart({ data }: RecentChartProps) {
  if (!data || data.length === 0) {
    return (
      <div className="bg-bg-secondary border border-bg-tertiary rounded-xl p-6">
        <h3 className="text-lg font-semibold mb-4">Recent Content</h3>
        <p className="text-text-secondary">No data available.</p>
      </div>
    )
  }

  const max = Math.max(...data.map((d) => d.count), 1)

  return (
    <div className="bg-bg-secondary border border-bg-tertiary rounded-xl p-6">
      <h3 className="text-lg font-semibold mb-6">Recent Content</h3>
      <div className="flex items-end gap-3 h-48">
        {data.map((item) => {
          const heightPercent = (item.count / max) * 100
          return (
            <div key={item.date} className="flex-1 flex flex-col items-center gap-2">
              <div className="w-full flex items-end justify-center h-36">
                <div
                  className="w-full max-w-[24px] bg-accent rounded-t-md transition-all"
                  style={{ height: `${heightPercent}%` }}
                  title={`${item.date}: ${item.count}`}
                />
              </div>
              <span className="text-[10px] text-text-secondary truncate w-full text-center">
                {item.date.slice(5)}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
