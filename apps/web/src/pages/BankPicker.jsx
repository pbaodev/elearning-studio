import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Library } from 'lucide-react'
import { DIFFS, QTYPES, diffName } from '../data'
import { Modal, Spinner } from '../ui'
import { uid } from '../store'
import { get } from '../api'

/** Thêm câu từ Question Bank vào đề đang soạn: chép bản chụp câu, giữ bankId để biết câu dùng chung giữa nhiều đề.
 * Thêm ở phía trình soạn (không gọi máy chủ) để bản tự lưu của trình soạn không ghi đè mất. */
export function BankPicker({ open, onClose, art, onAdd }) {
  const [scope, setScope] = useState('kit')
  const [f, setF] = useState({ type: '', level: '', q: '', approved: true })
  const [pick, setPick] = useState([])
  const params = new URLSearchParams(Object.entries({ kitId: scope === 'kit' ? art.kitId : '', type: f.type, level: f.level, q: f.q.trim(), approved: f.approved ? 'true' : '' }).filter(([, v]) => v))
  const list = useQuery({ queryKey: ['bank', params.toString()], queryFn: () => get(`/exams/questions?${params}`), enabled: open })
  const have = new Set(art.quiz.questions.map((x) => x.bankId).filter(Boolean))
  const rows = (list.data ?? []).filter((x) => x.originId !== art.id)
  const add = () => {
    const taken = new Set(art.quiz.questions.map((x) => x.id))
    const copies = rows.filter((x) => pick.includes(x.id)).map((x) => {
      const id = !x.body.id || taken.has(x.body.id) ? uid('q') : x.body.id
      taken.add(id)
      return { ...x.body, id, bankId: x.id, approved: x.approved }
    })
    onAdd(copies); setPick([]); onClose()
  }
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }))
  return (
    <Modal open={open} onClose={onClose} w={760} title="Thêm câu từ ngân hàng" sub="Câu hỏi của các Quiz khác. Câu thêm vào là bản chụp: sửa ở đề này thì tách thành câu riêng, không đổi đề kia."
      footer={<button className="btn-dark h-10" disabled={!pick.length} onClick={add}><Library size={16} />Thêm {pick.length} câu</button>}>
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <select aria-label="Phạm vi" className="field w-auto py-1.5" value={scope} onChange={(e) => setScope(e.target.value)}><option value="kit">Khóa này</option><option value="org">Cả công ty</option></select>
        <select aria-label="Dạng câu" className="field w-auto py-1.5" value={f.type} onChange={(e) => set('type', e.target.value)}><option value="">Mọi dạng</option>{Object.entries(QTYPES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select aria-label="Độ khó" className="field w-auto py-1.5" value={f.level} onChange={(e) => set('level', e.target.value)}><option value="">Mọi độ khó</option>{DIFFS.map((d) => <option key={d.v} value={d.v}>{d.name}</option>)}</select>
        <input aria-label="Tìm câu" className="field min-w-[160px] flex-1 py-1.5" placeholder="Tìm theo nội dung câu" value={f.q} onChange={(e) => set('q', e.target.value)} />
        <label className="flex items-center gap-1.5"><input type="checkbox" checked={f.approved} onChange={(e) => set('approved', e.target.checked)} />Chỉ câu đã duyệt</label>
      </div>
      <div className="mt-3 max-h-[420px] divide-y divide-line overflow-y-auto rounded-xl border border-line">
        {list.isLoading && <div className="p-4"><Spinner size={20} w={2} /></div>}
        {!list.isLoading && !rows.length && <p className="p-4 text-[14px] text-neutral-500">Không có câu phù hợp.</p>}
        {rows.map((x) => {
          const inExam = have.has(x.id)
          return (
            <label key={x.id} className={`flex items-start gap-3 px-3 py-2.5 text-[14px] ${inExam ? 'opacity-50' : 'cursor-pointer hover:bg-neutral-50'}`}>
              <input type="checkbox" className="mt-1" disabled={inExam} checked={pick.includes(x.id)} onChange={(e) => setPick((v) => (e.target.checked ? [...v, x.id] : v.filter((y) => y !== x.id)))} />
              <span className="min-w-0 flex-1">
                <span className="line-clamp-2">{x.q || 'Câu chưa có nội dung'}</span>
                <span className="mt-1 flex flex-wrap gap-1.5 text-[12px]">
                  <span className="chip bg-neutral-100">{QTYPES[x.type] ?? x.type}</span><span className="chip bg-neutral-100">{diffName(x.level)}</span>
                  {!x.approved && <span className="chip bg-amber-100 text-amber-700">Chưa duyệt</span>}
                  {inExam && <span className="chip bg-emerald-50 text-emerald-700">Đã có trong đề</span>}
                  <span className="text-neutral-500">{x.lessonTitle ?? x.kitTitle ?? ''}{x.usedIn.length ? ` · dùng trong ${x.usedIn.length} đề` : ''}</span>
                </span>
              </span>
            </label>
          )
        })}
      </div>
    </Modal>
  )
}
