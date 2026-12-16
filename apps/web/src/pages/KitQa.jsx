import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2 } from 'lucide-react'
import { Modal, Spinner } from '../ui'
import { get } from '../api'

/** Báo cáo QA của khóa: mục tiêu chưa có item dạy, item không trích kiến thức, khối không nguồn, thời lượng lệch, trùng tên */
export function KitQaModal({ open, kitId, onClose, onOpenItem }) {
  const q = useQuery({ queryKey: ['qa', kitId], queryFn: () => get(`/kits/${kitId}/qa`), enabled: open })
  const r = q.data
  return (
    <Modal open={open} onClose={onClose} title="Kiểm tra chất lượng khóa" sub={r ? `${r.totalMinutes} / ${r.targetMinutes} phút · ${r.count} vấn đề` : ''} w={760}
      footer={<><button className="btn-line h-10" onClick={() => q.refetch()}>Kiểm tra lại</button><button className="btn-dark h-10" onClick={onClose}>Đóng</button></>}>
      {!r ? <div className="grid place-items-center py-10"><Spinner /></div> : (
        <div className="space-y-4 text-[14px]">
          {r.issues.map((x) => <Issue key={x} text={x} />)}
          {r.uncoveredObjectives.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
              <div className="font-semibold text-amber-900">Mục tiêu chưa được phủ ({r.uncoveredObjectives.length})</div>
              <ul className="mt-1 space-y-0.5 text-amber-900">{r.uncoveredObjectives.map((o) => <li key={`${o.lesson}-${o.objective}`}>· <b>{o.lesson}:</b> {o.objective}</li>)}</ul>
            </div>
          )}
          {r.count === 0 && <div className="flex items-center gap-2 text-emerald-700"><CheckCircle2 size={18} />Không phát hiện vấn đề.</div>}
          {r.lessons.map((le) => (
            <div key={le.id} className="card p-4">
              <div className="flex items-center gap-2"><b className="flex-1">{le.title}</b><span className="text-[13px] text-neutral-500">{le.minutes} phút</span></div>
              {le.issues.map((x) => <Issue key={x} text={x} />)}
              <ul className="mt-2 space-y-1">
                {le.objectives.map((o) => (
                  <li key={o.id} className="flex gap-2 text-[13px]">
                    <span className={o.covered ? 'text-emerald-600' : 'text-amber-600'}>{o.covered ? '✓' : '!'}</span>
                    <span className="flex-1">{o.text}</span>
                    <span className="text-neutral-500">{o.taughtBy.length} item dạy · {o.checkedBy.length} Quiz</span>
                  </li>
                ))}
              </ul>
              {le.items.filter((i) => i.issues.length).map((i) => (
                <div key={i.id} className="mt-2 rounded-lg bg-neutral-50 px-3 py-2">
                  <button className="text-left font-medium hover:underline" onClick={() => onOpenItem(i.id)}>{i.title}</button>
                  {i.issues.map((x) => <div key={x} className="text-[13px] text-neutral-700">· {x}</div>)}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </Modal>
  )
}

const Issue = ({ text }) => <div className="mt-1 flex gap-2 text-[13px] text-amber-900"><AlertTriangle size={15} className="mt-0.5 shrink-0 text-amber-600" />{text}</div>
