// AI Slide Builder: bộ slide độc lập (không cần khóa). Danh sách trong Thư viện, tạo từ yêu cầu / tài liệu nguồn,
// AI lập dàn ý → người soạn duyệt → AI soạn slide → Slide Workspace (SlideWorkspace.jsx).
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Plus, Presentation, Sparkles, Trash2, X } from 'lucide-react'
import { useStore } from '../store'
import { Modal, Spinner } from '../ui'
import { get, post, put, del } from '../api'
import { useJob } from '../hooks'
import { SlideDeco, deckDeco, deckStyle } from '../deckTheme'
import { Slide } from './SlideKit'
import { SlideWorkspace } from './SlideWorkspace'

const MIN_SLIDES = 3, MAX_SLIDES = 20, MAX_POINTS = 5

export function DeckThumb({ s, theme, className = '' }) {
  return (
    <div className={`aspect-video overflow-hidden ${className}`} style={deckStyle(theme)}>
      <SlideDeco.Provider value={deckDeco(theme)}>{s ? <Slide s={s} n={1} /> : <div className="grid h-full place-items-center bg-neutral-100 text-[13px] text-neutral-500">Chưa có slide</div>}</SlideDeco.Provider>
    </div>
  )
}

const STATUS = { outline: ['Đang duyệt dàn ý', 'bg-amber-50 text-amber-700'], generating: ['AI đang soạn', 'bg-sky-50 text-sky-700'], ready: ['Sẵn sàng', 'bg-emerald-50 text-emerald-700'], failed: ['Soạn lỗi', 'bg-red-50 text-red-700'] }

/** Thẻ "Bộ slide" trong Thư viện */
export function SlideDecks() {
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: ['presentations'], queryFn: () => get('/presentations') })
  return (
    <div className="mt-5">
      <div className="flex items-center gap-3"><p className="flex-1 text-[14px] text-neutral-600">Bộ slide trình chiếu đứng riêng, không cần thuộc khóa học. Xuất PDF / PowerPoint, hoặc dùng làm Slide trong khóa.</p>
        <button className="btn-dark h-10" onClick={() => setOpen(true)}><Plus size={16} />Tạo bộ slide</button></div>
      {q.isLoading && <div className="mt-6"><Spinner /></div>}
      {q.data && !q.data.length && <div className="mt-6 rounded-2xl border border-dashed border-line px-6 py-12 text-center text-[14px] text-neutral-500">Chưa có bộ slide nào.</div>}
      <div className="mt-5 grid grid-cols-3 gap-5">{(q.data ?? []).map((p) => (
        <button key={p.id} onClick={() => nav(`/slides/${p.id}`)} className="card overflow-hidden text-left transition hover:shadow-pop">
          <DeckThumb s={p.cover} theme={p.theme} />
          <div className="p-4"><div className="flex items-center gap-1.5 text-[13px] font-medium"><Presentation size={14} className="text-orange-600" />Bộ slide · {p.slideCount} slide
            <span className={`ml-auto rounded-md px-2 py-0.5 text-[12px] font-semibold ${STATUS[p.status][1]}`}>{STATUS[p.status][0]}</span></div>
            <div className="mt-1.5 text-[16px] font-semibold">{p.title}</div><div className="mt-1 text-[13px] text-neutral-500">Cập nhật {new Date(p.updatedAt).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}</div></div>
        </button>))}</div>
      <NewDeckModal open={open} onClose={() => setOpen(false)} onCreated={(p) => nav(`/slides/${p.id}`)} />
    </div>
  )
}

export function NewDeckModal({ open, onClose, onCreated }) {
  const { say } = useStore()
  const qc = useQueryClient()
  const [o, setO] = useState({ prompt: '', audience: '', slideCount: 8, sourceIds: [], themeId: 'classic' })
  const [busy, setBusy] = useState(false)
  const sources = useQuery({ queryKey: ['sources'], queryFn: () => get('/sources'), enabled: open })
  const themes = useQuery({ queryKey: ['slide-themes'], queryFn: () => get('/slide-themes'), enabled: open })
  const set = (k, v) => setO((x) => ({ ...x, [k]: v }))
  const usable = (sources.data ?? []).filter((x) => x.status === 'ready')
  const create = async (blank) => {
    setBusy(true)
    try {
      const p = await post('/presentations', blank ? { blank: true, title: o.prompt.trim().slice(0, 120) || undefined, themeId: o.themeId } : { ...o, audience: o.audience || undefined })
      qc.invalidateQueries({ queryKey: ['presentations'] }); onClose(); onCreated(p)
    } catch (e) { say(e.message) } finally { setBusy(false) }
  }
  return (
    <Modal open={open} onClose={onClose} w={680} title="Tạo bộ slide" sub="Mô tả bộ slide cần làm. AI lập dàn ý để bạn duyệt trước, rồi mới soạn slide và ghi chú người trình bày. Chọn tài liệu nguồn thì nội dung bám tài liệu và có trích nguồn."
      footer={<><button className="btn-line mr-auto h-10" disabled={busy} onClick={() => create(true)}>Tạo bộ trống, tự soạn</button>
        <button className="btn-dark h-10" disabled={busy || o.prompt.trim().length < 5} onClick={() => create(false)}>{busy ? <Spinner size={18} w={2} /> : <><Sparkles size={16} />Lập dàn ý</>}</button></>}>
      <div className="space-y-4 text-[14px]">
        <label className="block"><div className="mb-1 font-medium">Bộ slide về gì</div>
          <textarea className="field min-h-[90px]" value={o.prompt} onChange={(e) => set('prompt', e.target.value)} placeholder="Ví dụ: Giới thiệu quy trình nghỉ phép cho nhân viên mới, nhấn mạnh hạn gửi đơn và người duyệt" /></label>
        <div className="grid grid-cols-[1fr_160px] gap-3">
          <label><div className="mb-1 font-medium">Người nghe</div><input className="field py-2" value={o.audience} onChange={(e) => set('audience', e.target.value)} placeholder="Nhân viên mới, quản lý…" /></label>
          <label><div className="mb-1 font-medium">Số slide</div><input type="number" min={MIN_SLIDES} max={MAX_SLIDES} className="field py-2 text-right" value={o.slideCount} onChange={(e) => set('slideCount', Math.max(MIN_SLIDES, Math.min(MAX_SLIDES, +e.target.value || MIN_SLIDES)))} /></label>
        </div>
        <div><div className="mb-1 font-medium">Theme</div>
          <div className="flex flex-wrap gap-2">{(themes.data ?? []).map((t) => (
            <button key={t.id} type="button" onClick={() => set('themeId', t.id)} className={`flex items-center gap-2 rounded-full border px-3 py-1.5 ${o.themeId === t.id ? 'border-ink bg-neutral-50 font-semibold' : 'border-line'}`}>
              <span className="h-4 w-4 rounded-full border border-black/10" style={{ background: t.tokens.accent }} />{t.name}</button>))}</div>
          <p className="mt-1 text-[12px] text-neutral-500">Brand kit mặc định của công ty (nếu có) đè màu nhấn và font lên theme. Đổi được sau.</p></div>
        <div><div className="mb-1 font-medium">Tài liệu nguồn <span className="font-normal text-neutral-500">(không bắt buộc)</span></div>
          <div className="max-h-[170px] divide-y divide-line overflow-y-auto rounded-xl border border-line">
            {sources.isLoading && <div className="p-3"><Spinner size={18} w={2} /></div>}
            {sources.data && !usable.length && <div className="p-3 text-neutral-500">Chưa có tài liệu nguồn đã xử lý xong.</div>}
            {usable.map((x) => <label key={x.id} className="flex cursor-pointer items-center gap-2 px-3 py-2 hover:bg-neutral-50">
              <input type="checkbox" checked={o.sourceIds.includes(x.id)} onChange={(e) => set('sourceIds', e.target.checked ? [...o.sourceIds, x.id] : o.sourceIds.filter((y) => y !== x.id))} />
              <span className="flex-1 truncate">{x.name}</span></label>)}
          </div></div>
      </div>
    </Modal>
  )
}

/** /slides/:id — duyệt dàn ý, chờ AI soạn, rồi mở Slide Workspace */
export function SlideStudio() {
  const { id } = useParams()
  const q = useQuery({ queryKey: ['presentation', id], queryFn: () => get(`/presentations/${id}`) })
  if (q.isLoading) return <div className="grid h-full place-items-center"><Spinner /></div>
  if (q.error) return <div className="grid h-full place-items-center text-[15px] text-neutral-600">{q.error.message}</div>
  const p = q.data
  if (p.status === 'ready') return <SlideWorkspace initial={p} onReload={() => q.refetch()} />
  if (p.status === 'generating') return <Generating p={p} onDone={() => q.refetch()} />
  return <OutlineStep p={p} onChanged={() => q.refetch()} />
}

function Header({ title, children }) {
  const nav = useNavigate()
  return (
    <div className="flex items-center gap-3 border-b border-line px-6 py-3">
      <button className="grid h-9 w-9 place-items-center rounded-full hover:bg-neutral-100" onClick={() => nav('/library?tab=slides')} aria-label="Về Thư viện"><ArrowLeft size={18} /></button>
      <div className="min-w-0 flex-1"><div className="text-[12px] text-neutral-500">Bộ slide</div><div className="truncate text-[17px] font-semibold">{title}</div></div>
      {children}
    </div>
  )
}

function Generating({ p, onDone }) {
  const job = useJob(p.jobId, { onDone })
  return (
    <div className="flex h-full flex-col"><Header title={p.title} />
      <div className="grid flex-1 place-items-center"><div className="w-[420px] text-center"><Spinner />
        <div className="mt-4 text-[18px] font-semibold">AI đang soạn {p.outline.length} slide</div>
        <div className="mt-1 text-[14px] text-neutral-600">{job?.message ?? 'Đang chờ đến lượt'}</div>
        <div className="mt-4 h-2 rounded-full bg-neutral-200"><div className="h-2 rounded-full bg-ink transition-all" style={{ width: `${job?.progress ?? 5}%` }} /></div></div></div>
    </div>
  )
}

/** Dàn ý AI lập: sửa tên slide, ý chính, thêm / bớt / đổi thứ tự rồi bấm Soạn slide */
function OutlineStep({ p, onChanged }) {
  const { say } = useStore()
  const nav = useNavigate()
  const qc = useQueryClient()
  const [rows, setRows] = useState(p.outline)
  const [busy, setBusy] = useState(false)
  const edit = (i, patch) => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  const move = (i, d) => setRows((r) => { const n = [...r]; const [x] = n.splice(i, 1); n.splice(i + d, 0, x); return n })
  const clean = rows.map((x) => ({ title: x.title.trim() || 'Slide', points: x.points.map((y) => y.trim()).filter(Boolean).slice(0, MAX_POINTS) }))
  const go = async () => {
    setBusy(true)
    try {
      const saved = await put(`/presentations/${p.id}/outline`, { rev: p.rev, outline: clean })
      await post(`/presentations/${saved.id}/generate`)
      onChanged()
    } catch (e) { say(e.message); if (e.status === 409) onChanged() } finally { setBusy(false) }
  }
  const remove = async () => { if (!confirm('Xóa bộ slide này?')) return; await del(`/presentations/${p.id}`); qc.invalidateQueries({ queryKey: ['presentations'] }); nav('/library?tab=slides') }
  return (
    <div className="flex h-full flex-col">
      <Header title={p.title}>
        <button className="btn-line h-10" onClick={remove}><Trash2 size={15} />Xóa</button>
        <button className="btn-dark h-10" disabled={busy || !rows.length} onClick={go}>{busy ? <Spinner size={18} w={2} /> : <><Sparkles size={16} />Duyệt dàn ý, soạn {rows.length} slide</>}</button>
      </Header>
      <div className="scroll-thin flex-1 overflow-y-auto bg-neutral-50 px-6 py-8">
        <div className="mx-auto max-w-[760px]">
          {p.status === 'failed' && <div className="mb-4 rounded-xl bg-red-50 px-4 py-3 text-[14px] text-red-700">Lần soạn trước bị lỗi. Kiểm tra dàn ý rồi bấm soạn lại.</div>}
          <div className="text-[22px] font-semibold">Dàn ý</div>
          <p className="mt-1 text-[14px] text-neutral-600">Mỗi dòng là một slide. Sửa tên và ý chính; AI soạn slide đúng theo thứ tự này. {p.brief?.sourceIds?.length ? `Bám ${p.brief.sourceIds.length} tài liệu nguồn.` : 'Không có tài liệu nguồn: AI dùng kiến thức chung, cần rà lại.'}</p>
          <div className="mt-5 space-y-3">{rows.map((x, i) => (
            <div key={i} className="card flex gap-3 p-4">
              <div className="flex w-8 flex-col items-center gap-1 pt-1 text-[13px] font-semibold text-neutral-500">{i + 1}
                <button disabled={!i} onClick={() => move(i, -1)} className="text-[12px] disabled:opacity-30" aria-label="Lên">▲</button>
                <button disabled={i === rows.length - 1} onClick={() => move(i, 1)} className="text-[12px] disabled:opacity-30" aria-label="Xuống">▼</button></div>
              <div className="flex-1">
                <input className="w-full text-[16px] font-semibold outline-none" value={x.title} onChange={(e) => edit(i, { title: e.target.value })} aria-label={`Tên slide ${i + 1}`} />
                <textarea className="mt-1 w-full resize-none text-[14px] text-neutral-700 outline-none" rows={Math.max(2, x.points.length)} value={x.points.join('\n')} placeholder="Mỗi dòng một ý chính"
                  onChange={(e) => edit(i, { points: e.target.value.split('\n') })} aria-label={`Ý chính slide ${i + 1}`} />
              </div>
              <button disabled={rows.length <= 1} onClick={() => setRows((r) => r.filter((_, j) => j !== i))} className="grid h-8 w-8 place-items-center rounded-full text-neutral-400 hover:bg-neutral-100 disabled:opacity-30" aria-label="Bỏ slide"><X size={16} /></button>
            </div>))}</div>
          <button disabled={rows.length >= MAX_SLIDES} onClick={() => setRows((r) => [...r, { title: 'Slide mới', points: [] }])} className="btn-line mt-3 h-10"><Plus size={16} />Thêm slide</button>
        </div>
      </div>
    </div>
  )
}
