import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ChevronDown, ChevronRight, ChevronUp, Plus, Trash2, RotateCw, AlertTriangle, Send, ClipboardCheck, Settings2, Target, X } from 'lucide-react'
import { FORMATS, ROLES, rolesFor } from '../data'
import { FormatGlyph, Modal, Spinner, Status, Tip } from '../ui'
import { Editable } from '../edit'

const pad = (n) => String(n).padStart(2, '0')
const swap = (list, i, j) => list.map((x, k) => (k === i ? list[j] : k === j ? list[i] : x))


const MAX_MINUTES = 600

/** Metadata của item: mục đích sư phạm, bắt buộc, mục tiêu bài phục vụ, thời lượng (để trống: ước lượng theo nội dung) */
export function ItemSettings({ item, lesson, onClose, onSave }) {
  const [role, setRole] = useState(item.role)
  const [required, setRequired] = useState(item.required)
  const [objectiveIds, setObjectiveIds] = useState(item.objectiveIds ?? [])
  const [minutes, setMinutes] = useState(item.durationMinutes ?? '')
  const roles = rolesFor(item.type, lesson.kind)
  const objectives = lesson.objectives ?? []
  const save = () => onSave({ ...(role ? { role } : {}), required, objectiveIds, durationMinutes: minutes === '' ? 0 : Math.max(1, Math.min(MAX_MINUTES, +minutes || 1)) })
  return (
    <Modal open onClose={onClose} w={520} title="Thiết lập item" sub={`${FORMATS[item.type]?.name ?? item.type} · ${item.title}`}
      footer={<><button className="btn-line h-10" onClick={onClose}>Hủy</button><button className="btn-dark h-10" onClick={save}>Lưu</button></>}>
      <div className="space-y-5 text-[14px]">
        {roles.length > 0 && <div><div className="mb-1.5 font-medium">Mục đích sư phạm</div>
          <div className="grid grid-cols-2 gap-2">{roles.map((k) => <button key={k} type="button" onClick={() => setRole(k)} className={`rounded-xl border px-3 py-2 text-left ${role === k ? 'border-ink bg-neutral-50 font-semibold' : 'border-line hover:bg-neutral-50'}`}>{ROLES[k].name}</button>)}</div>
          <p className="mt-1 text-[12px] text-neutral-500">Dạng nội dung ({FORMATS[item.type]?.name}) và mục đích là hai thứ khác nhau: cùng một Bài đọc có thể để truyền đạt, thực hành hoặc tham khảo.</p></div>}
        <label className="flex items-center gap-2"><input type="checkbox" checked={required} onChange={(e) => setRequired(e.target.checked)} /><span><b>Bắt buộc</b> · người học phải hoàn thành item này để hoàn thành khóa</span></label>
        <div><div className="mb-1.5 font-medium">Mục tiêu của bài mà item phục vụ</div>
          {objectives.length === 0 ? <p className="text-neutral-500">Bài chưa có mục tiêu. Thêm mục tiêu ở thẻ bài học.</p>
            : objectives.map((o) => <label key={o.id} className="flex items-start gap-2 py-1"><input type="checkbox" className="mt-1" checked={objectiveIds.includes(o.id)} onChange={(e) => setObjectiveIds((v) => (e.target.checked ? [...v, o.id] : v.filter((x) => x !== o.id)))} />{o.text}</label>)}</div>
        <label className="block"><div className="mb-1.5 font-medium">Thời lượng</div>
          <div className="flex items-center gap-2"><input type="number" min={1} max={MAX_MINUTES} className="field w-28 py-1.5 text-right" value={minutes} placeholder={String(item.estimatedMinutes ?? '')} onChange={(e) => setMinutes(e.target.value)} /><span className="text-neutral-600">phút · để trống: ước lượng {item.estimatedMinutes ?? '?'} phút theo nội dung</span></div></label>
      </div>
    </Modal>
  )
}

/** Mục tiêu của bài: thêm, sửa, xóa từng dòng; mục tiêu giữ id để item vẫn tham chiếu đúng */
function Objectives({ lesson, onChange }) {
  const list = lesson.objectives ?? []
  return (
    <div className="border-t border-line px-4 py-2.5">
      <div className="flex items-center gap-2 text-[13px] font-semibold text-neutral-600"><Target size={14} />Mục tiêu bài học</div>
      {list.map((o, i) => (
        <div key={o.id} className="group/o mt-1 flex items-start gap-2 text-[14px]"><span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-neutral-400" />
          <Editable value={o.text} className="block flex-1" placeholder="Người học làm được gì sau bài" onChange={(v) => onChange(list.map((x, j) => (j === i ? { ...x, text: v } : x)).filter((x) => x.text.trim()))} />
          <button title="Xóa mục tiêu" onClick={() => onChange(list.filter((_, j) => j !== i))} className="text-neutral-400 opacity-0 hover:text-red-600 group-hover/o:opacity-100"><X size={14} /></button></div>))}
      <button className="mt-1 text-[13px] font-medium text-sky-700" onClick={() => onChange([...list, { text: 'Mục tiêu mới' }])}>+ Thêm mục tiêu</button>
    </div>
  )
}

/** Một Learning Item trong bài: mở thẳng trình soạn của dạng item, thiết lập, xuất bản, soạn lại khi lỗi, đổi thứ tự, xóa */
function ItemRow({ a, first, last, onMove, onPublish, onRegen, onRemove, onSettings }) {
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
          <div className="flex flex-wrap items-center gap-1.5 text-[13px] text-neutral-500">{FORMATS[a.type]?.name ?? a.type}
            {a.role && <span className="chip bg-neutral-100 py-0 text-[12px]">{ROLES[a.role]?.name ?? a.role}</span>}
            {a.required === false && <span className="chip bg-neutral-100 py-0 text-[12px]">Không bắt buộc</span>}
            {a.objectiveIds?.length > 0 && <span className="chip bg-sky-50 py-0 text-[12px] text-sky-700">{a.objectiveIds.length} mục tiêu</span>}
            <span>{busy ? '· AI đang soạn…' : `· ${a.minutes} phút`}</span></div>
        </div>
      </div>
      {failed ? <span className="flex items-center gap-1 text-[13px] font-medium text-red-700"><AlertTriangle size={14} />AI soạn lỗi</span> : <Status s={a.status} />}
      <div className="flex items-center opacity-0 transition group-hover:opacity-100 group-focus-within:opacity-100">
        <Tip label="Lên" disabled={first} onClick={() => onMove(-1)}><ChevronUp size={16} /></Tip>
        <Tip label="Xuống" disabled={last} onClick={() => onMove(1)}><ChevronDown size={16} /></Tip>
        {failed ? <Tip label="Soạn lại" onClick={onRegen}><RotateCw size={16} /></Tip>
          : <Tip label="Xuất bản" disabled={busy} onClick={onPublish}><Send size={16} /></Tip>}
        <Tip label="Thiết lập" disabled={busy} onClick={onSettings}><Settings2 size={16} /></Tip>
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
            onPublish={() => actions.publish(a)} onRegen={() => actions.regen(a)} onRemove={() => actions.removeItem(a)} onSettings={() => actions.settings(a, lesson)} />
        ))}
        {!exam && <Objectives lesson={lesson} onChange={(v) => actions.setObjectives(lesson, v)} />}
        <div className="flex gap-2 border-t border-line px-4 py-2">
          {!exam && <button className="btn-line btn-sm h-8" onClick={() => actions.addItem(lesson)}><Plus size={15} />Thêm Learning Item</button>}
          <button className="btn-line btn-sm h-8" onClick={() => actions.createExam(lesson)}><ClipboardCheck size={15} />{exam ? 'Tạo Quiz đánh giá cuối khóa' : 'Tạo Quiz'}</button>
        </div>
      </div>}
    </div>
  )
}

/** Cây Course → Lesson → Learning Item. Bài Đánh giá cuối khóa luôn đứng cuối */
export function LessonTree({ lessons, actions }) {
  const normal = lessons.filter((l) => l.kind !== 'assessment')
  const exam = lessons.find((l) => l.kind === 'assessment')
  return (
    <div className="mt-4 space-y-3">
      {normal.map((l, i) => <LessonCard key={l.id} lesson={l} no={i + 1} first={i === 0} last={i === normal.length - 1} actions={actions} />)}
      <button className="flex w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-line py-3 text-[15px] font-medium text-neutral-600 hover:bg-neutral-50" onClick={actions.addLesson}><Plus size={16} />Thêm bài học</button>
      {exam ? <LessonCard lesson={exam} first last actions={actions} />
        : <button className="btn-line h-10 w-full" onClick={() => actions.createExam(null)}><ClipboardCheck size={16} />Tạo Quiz đánh giá cuối khóa</button>}
    </div>
  )
}
