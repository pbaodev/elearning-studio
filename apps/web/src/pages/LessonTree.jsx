import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronDown, ChevronRight, ChevronUp, Plus, Trash2, RotateCw, AlertTriangle, Send, ClipboardCheck } from 'lucide-react'
import { FORMATS } from '../data'
import { FormatGlyph, Spinner, Status, Tip } from '../ui'
import { Editable } from '../edit'

const pad = (n) => String(n).padStart(2, '0')
const swap = (list, i, j) => list.map((x, k) => (k === i ? list[j] : k === j ? list[i] : x))


/** Một Learning Item trong bài: mở để sửa, xuất bản, soạn lại khi lỗi, đổi thứ tự, xóa */
function ItemRow({ a, first, last, onMove, onPublish, onRegen, onRemove }) {
  const nav = useNavigate()
  const busy = a.status === 'generating'
  const failed = a.status === 'failed'
  const open = () => { if (!busy && !failed) nav(`/edit/${a.id}`) }
  return (
    <div className="group flex items-center gap-3 border-t border-line px-4 py-2.5 first:border-t-0 hover:bg-neutral-50">
      <div role="button" tabIndex={0} onClick={open} onKeyDown={(e) => { if (e.key === 'Enter') open() }} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 outline-none focus-visible:ring-2 focus-visible:ring-sky-400">
        {busy ? <Spinner size={18} w={2} /> : <FormatGlyph type={a.type} size={18} />}
        <div className="min-w-0 flex-1">
          <div className="truncate text-[15px] font-medium">{a.title}</div>
          <div className="text-[13px] text-neutral-500">{FORMATS[a.type]?.name ?? a.type}{busy ? ' · AI đang soạn…' : ` · ${a.minutes} phút`}</div>
        </div>
      </div>
      {failed ? <span className="flex items-center gap-1 text-[13px] font-medium text-red-700"><AlertTriangle size={14} />AI soạn lỗi</span> : <Status s={a.status} />}
      <div className="flex items-center opacity-0 transition group-hover:opacity-100 group-focus-within:opacity-100">
        <Tip label="Lên" disabled={first} onClick={() => onMove(-1)}><ChevronUp size={16} /></Tip>
        <Tip label="Xuống" disabled={last} onClick={() => onMove(1)}><ChevronDown size={16} /></Tip>
        {failed ? <Tip label="Soạn lại" onClick={onRegen}><RotateCw size={16} /></Tip>
          : <Tip label="Xuất bản" disabled={busy} onClick={onPublish}><Send size={16} /></Tip>}
        <Tip label="Xóa item" onClick={onRemove}><Trash2 size={16} /></Tip>
      </div>
    </div>
  )
}

/** Một bài học: số thứ tự, tên sửa tại chỗ, tổng hoạt động/phút, danh sách item */
function LessonCard({ lesson, no, first, last, actions }) {
  const [open, setOpen] = useState(true)
  const exam = lesson.kind === 'assessment'
  const items = lesson.items
  const moveItem = (i, d) => actions.orderItems(lesson, swap(items, i, i + d).map((a) => a.id))
  return (
    <div className="card overflow-hidden">
      <div className="group flex items-center gap-3 px-4 py-3.5">
        <button onClick={() => setOpen(!open)} className="icon-btn h-8 w-8" aria-label={open ? 'Thu gọn' : 'Mở rộng'}>{open ? <ChevronDown size={18} /> : <ChevronRight size={18} />}</button>
        <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg text-[14px] font-semibold ${exam ? 'bg-amber-50 text-amber-700' : 'bg-sky-50 text-sky-700'}`}>{exam ? <ClipboardCheck size={18} /> : pad(no)}</span>
        <div className="min-w-0 flex-1">
          <div className="text-[16px] font-semibold"><Editable value={lesson.title} className="block" placeholder="Tên bài học" onChange={(v) => actions.rename(lesson, v)} /></div>
          <div className="text-[13px] text-neutral-500">{items.length} hoạt động · {lesson.minutes} phút</div>
        </div>
        {!exam && <div className="flex items-center opacity-0 transition group-hover:opacity-100 group-focus-within:opacity-100">
          <Tip label="Lên" disabled={first} onClick={() => actions.moveLesson(lesson, -1)}><ChevronUp size={16} /></Tip>
          <Tip label="Xuống" disabled={last} onClick={() => actions.moveLesson(lesson, 1)}><ChevronDown size={16} /></Tip>
          <Tip label="Xóa bài học" onClick={() => actions.removeLesson(lesson)}><Trash2 size={16} /></Tip>
        </div>}
      </div>
      {open && <div className="border-t border-line">
        {items.length === 0 && <div className="px-4 py-3 text-[14px] text-neutral-500">Chưa có hoạt động nào.</div>}
        {items.map((a, i) => (
          <ItemRow key={a.id} a={a} first={i === 0} last={i === items.length - 1} onMove={(d) => moveItem(i, d)}
            onPublish={() => actions.publish(a)} onRegen={() => actions.regen(a)} onRemove={() => actions.removeItem(a)} />
        ))}
        <div className="border-t border-line px-4 py-2">
          {exam ? <button className="btn-line btn-sm h-8" onClick={actions.createExam}><Plus size={15} />Tạo đề kiểm tra</button>
            : <button className="btn-line btn-sm h-8" onClick={() => actions.addItem(lesson)}><Plus size={15} />Thêm Learning Item</button>}
        </div>
      </div>}
    </div>
  )
}

/** Cây Course → Lesson → Learning Item. Bài kiểm tra cuối khóa luôn đứng cuối */
export function LessonTree({ lessons, actions }) {
  const normal = lessons.filter((l) => l.kind !== 'assessment')
  const exam = lessons.find((l) => l.kind === 'assessment')
  return (
    <div className="mt-4 space-y-3">
      {normal.map((l, i) => <LessonCard key={l.id} lesson={l} no={i + 1} first={i === 0} last={i === normal.length - 1} actions={actions} />)}
      <button className="flex w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-line py-3 text-[15px] font-medium text-neutral-600 hover:bg-neutral-50" onClick={actions.addLesson}><Plus size={16} />Thêm bài học</button>
      {exam ? <LessonCard lesson={exam} first last actions={actions} />
        : <button className="btn-line h-10 w-full" onClick={actions.createExam}><ClipboardCheck size={16} />Tạo đề kiểm tra cuối khóa</button>}
    </div>
  )
}
