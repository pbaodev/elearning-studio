// Các lần phát hành khóa (Course Release): mỗi lần chụp cả cấu trúc khóa (thứ tự bài, thứ tự item, phiên bản nội dung)
// và ghi lại thay đổi so với lần trước. Gói SCORM của một lần phát hành dựng lại đúng cấu trúc lúc đó.
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, Download, History } from 'lucide-react'
import { get } from '../api'

const fmt = (s) => new Date(s).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
const VISIBLE_CHANGES = 8

function Release({ r, kitId, latest }) {
  const [open, setOpen] = useState(latest)
  const lessons = r.snapshot.lessons.filter((l) => l.items.length)
  return (
    <div className="border-t border-line first:border-t-0">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-neutral-50">
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
        <span className="font-semibold">Phiên bản {r.version}</span>
        <span className="text-[13px] text-neutral-500">{fmt(r.createdAt)} · {lessons.length} bài · {r.items} item · {r.changes.length} thay đổi</span>
        {r.note && <span className="truncate text-[13px] text-neutral-600">· {r.note}</span>}
        <div className="flex-1" />
        <a href={`/api/kits/${kitId}/releases/${r.version}/scorm`} onClick={(e) => e.stopPropagation()} className="btn-line btn-sm h-8"><Download size={14} />Gói SCORM</a>
      </button>
      {open && <div className="grid grid-cols-2 gap-6 px-11 pb-4 text-[13px]">
        <div><div className="mb-1 font-semibold text-neutral-600">Cấu trúc</div>
          {lessons.map((l, i) => <div key={l.id} className="mt-1"><div className="font-medium">{l.kind === 'assessment' ? l.title : `${i + 1}. ${l.title}`}</div>
            {l.items.map((it) => <div key={it.id} className="truncate pl-4 text-neutral-600">{it.title} <span className="text-neutral-400">· v{it.version}</span></div>)}</div>)}</div>
        <div><div className="mb-1 font-semibold text-neutral-600">Thay đổi so với lần trước</div>
          {r.changes.length === 0 ? <div className="text-neutral-500">Lần phát hành đầu tiên.</div>
            : r.changes.slice(0, VISIBLE_CHANGES).map((c, i) => <div key={i} className="mt-1 text-neutral-700">· {c.label}</div>)}
          {r.changes.length > VISIBLE_CHANGES && <div className="mt-1 text-neutral-500">và {r.changes.length - VISIBLE_CHANGES} thay đổi khác</div>}</div>
      </div>}
    </div>
  )
}

export function Releases({ kitId }) {
  const q = useQuery({ queryKey: ['releases', kitId], queryFn: () => get(`/kits/${kitId}/releases`) })
  const list = q.data ?? []
  if (!list.length) return null
  return (
    <div className="mt-8">
      <h2 className="flex items-center gap-2 text-[17px] font-semibold"><History size={18} />Lịch sử phát hành</h2>
      <div className="card mt-3 overflow-hidden">{list.map((r, i) => <Release key={r.id} r={r} kitId={kitId} latest={i === 0} />)}</div>
    </div>
  )
}
