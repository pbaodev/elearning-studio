// Trình học trong gói SCORM: cùng giao diện học của LMS, dữ liệu lấy từ course.js trong gói,
// tiến độ và điểm ghi về LMS nhận gói qua SCORM 1.2.
import { StrictMode, useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { ArrowRight, CheckCircle2, ChevronLeft, Info } from 'lucide-react'
import '../index.css'
import { IMG, FORMATS, ROLES } from '../data'
import { StoreProvider, queryClient } from '../store'
import { Thumb, FormatGlyph } from '../ui'
import { ThemeScope } from '../theme'
import { OfflineCtx } from '../offline'
import { ApiError } from '../api'
import { Player, READ_UNIT } from '../pages/Preview'
import { OfflineQuiz } from './Quiz'
import { connect } from './scorm'

const C = window.COURSE
// ảnh có sẵn đã được đóng vào gói: dùng tệp trong gói thay cho đường dẫn ngoài
for (const [k, src] of Object.entries(C.presets ?? {})) if (IMG[k]) IMG[k] = { ...IMG[k], src }

/** Các phần cần học của một item; Quiz không có phần học, hoàn thành theo kết quả làm bài */
function unitsOf(a) {
  if (a.type === 'text') return [READ_UNIT]
  if (a.type === 'video') return (a.chapters ?? []).map((x) => `t${x.t}`)
  if (a.type === 'deck') return (a.slides ?? []).map((s) => s.id)
  if (a.type === 'scenario') return ['end']
  if (a.type === 'guide') return (a.steps ?? []).map((_, i) => `s${i}`)
  return []
}

// Gói theo bài (?lesson=<id>): mỗi bài là một SCO riêng trên LMS, chỉ hiện bài đó
const SCOPE = new URLSearchParams(window.location.search).get('lesson') ?? ''
C.lessons = (C.lessons ?? []).map((l, i) => ({ ...l, no: i + 1 }))
if (SCOPE && C.lessons?.some((l) => l.id === SCOPE)) {
  C.lessons = C.lessons.filter((l) => l.id === SCOPE)
  C.items = C.items.filter((a) => a.lessonId === SCOPE)
}
const lms = connect(C.course.id, SCOPE)
const saved = lms.load()
const keyOf = (a) => a.key ?? a.id
/** Tiến độ lưu theo khóa ổn định của item (p: khóa → chỉ số các phần đã học, q: khóa → điểm Quiz), vừa 4096 ký tự của
 * SCORM 1.2 và không lệch khi bản phát hành sau thêm / bớt / đổi thứ tự item. Dữ liệu kiểu cũ (mảng theo thứ tự) vẫn đọc được. */
function restore(s) {
  const byIndex = Array.isArray(s.p)
  const p = (a, i) => (byIndex ? s.p[i] : s.p?.[keyOf(a)]) ?? []
  const q = (a, i) => (byIndex ? s.q?.[i] : s.q?.[keyOf(a)])
  return {
    done: C.items.map((a, i) => p(a, i).map((j) => unitsOf(a)[j]).filter(Boolean)),
    quiz: Object.fromEntries(C.items.map((a, i) => [i, q(a, i)]).filter(([, x]) => x != null)),
  }
}
const state = restore(saved)
const pct = (i) => { const u = unitsOf(C.items[i]); return u.length ? Math.round((100 * state.done[i].length) / u.length) : 100 }
/** Hoàn thành item: Kiểm tra nhanh chỉ cần làm; Kiểm tra cuối bài cần đạt điểm (chấm tại chỗ); item khác học hết các phần */
function itemDone(i) {
  const quiz = C.items[i].offlineQuiz
  if (!quiz) return pct(i) >= 100
  if (!quiz.mustPass) return state.quiz[i] != null
  return state.quiz[i] >= quiz.passScore
}
// chỉ item bắt buộc quyết định hoàn thành khóa
const courseDone = () => C.items.every((a, i) => a.required === false || itemDone(i))

function persist() {
  const p = Object.fromEntries(C.items.map((a, i) => [keyOf(a), state.done[i].map((u) => unitsOf(a).indexOf(u)).filter((j) => j >= 0)]).filter(([, x]) => x.length))
  const q = Object.fromEntries(Object.entries(state.quiz).map(([i, x]) => [keyOf(C.items[i]), x]))
  lms.save({ v: 2, p, q })
  // Quiz trong gói không tính vào điểm khóa (Q3): chỉ báo hoàn thành; điểm chính thức ở Đánh giá cuối khóa (QTI)
  lms.report({ status: courseDone() ? 'completed' : 'incomplete' })
  window.dispatchEvent(new Event('lms-progress'))
}
// học dở lần trước ở item nào
const lastAt = () => { const i = C.items.findIndex((a) => keyOf(a) === lms.location()); return i >= 0 && !itemDone(i) ? i : -1 }

// Trình học dùng chung gọi API; trong gói chỉ có ghi tiến độ là xử lý cục bộ
window.__LMS_OFFLINE__ = async (path, { method, body }) => {
  const m = /^\/learn\/a\/([^/]+)\/progress$/.exec(path)
  if (m && method === 'POST') {
    const i = C.items.findIndex((a) => a.id === m[1])
    if (i < 0) return { done: [], percent: 0 }
    const units = unitsOf(C.items[i])
    if (units.includes(body.unit) && !state.done[i].includes(body.unit)) { state.done[i] = [...state.done[i], body.unit]; persist() }
    return { done: state.done[i], percent: pct(i) }
  }
  throw new ApiError(0, 'offline', 'Tính năng này cần kết nối tới LMS gốc')
}
window.addEventListener('pagehide', () => lms.finish(courseDone()))

function useTick() {
  const [, set] = useState(0)
  useEffect(() => { const h = () => set((x) => x + 1); window.addEventListener('lms-progress', h); return () => window.removeEventListener('lms-progress', h) }, [])
}

function ItemRow({ a, i, onOpen }) {
  const ok = itemDone(i)
  const kind = a.role && ROLES[a.role] && a.type === 'exam' ? ROLES[a.role].name : FORMATS[a.type].name
  const status = ok ? 'Đã xong' : pct(i) && !a.offlineQuiz ? `Đã học ${pct(i)}%` : 'Chưa học'
  return (
    <button onClick={() => onOpen(i)} className="group flex w-full items-center gap-4 px-4 py-4 text-left hover:bg-neutral-50">
      <span className={`grid h-7 w-7 shrink-0 place-items-center rounded-full text-[13px] font-semibold ${ok ? 'bg-emerald-100 text-emerald-700' : 'bg-neutral-100 text-neutral-600'}`}>{ok ? <CheckCircle2 size={16} /> : i + 1}</span>
      <Thumb img={a.img} className="h-[72px] w-[128px] shrink-0 rounded-lg"><span className="absolute bottom-1.5 left-1.5 grid h-6 w-6 place-items-center rounded-md bg-white/95 shadow-sm"><FormatGlyph type={a.type} size={14} /></span></Thumb>
      <div className="min-w-0 flex-1"><div className="text-[13px] font-medium text-neutral-500">{kind}{a.required === false ? ' · không bắt buộc' : ''}</div><div className="truncate text-[16px] font-semibold group-hover:underline">{a.title}</div>{a.summary && <div className="truncate text-[13px] text-neutral-500">{a.summary}</div>}</div>
      <span className={`w-28 shrink-0 text-right text-[13px] ${ok ? 'text-emerald-700' : pct(i) ? 'text-sky-700' : 'text-neutral-500'}`}>{status}</span>
    </button>
  )
}

const lessonMinutes = (rows) => rows.reduce((n, [a]) => n + (a.minutes ?? 0), 0)

function Home({ onOpen }) {
  useTick()
  const total = Math.round(C.items.reduce((n, _, i) => n + (itemDone(i) ? 100 : pct(i)), 0) / C.items.length)
  const resume = lastAt()
  const next = resume >= 0 ? resume : C.items.findIndex((_, i) => !itemDone(i))
  return (
    <div className="mx-auto max-w-[880px] px-6 pb-20 pt-8">
      <Thumb img={C.course.img} className="h-48 rounded-2xl"><div className="absolute inset-0 bg-gradient-to-t from-black/70 via-black/20 to-transparent" />
        <div className="absolute inset-x-6 bottom-5 text-white"><div className="text-[13px] font-semibold uppercase tracking-wider text-white/80">Khóa học · {C.items.length} phần</div><h1 className="mt-1 font-lato text-[32px] font-black leading-tight">{C.course.title}</h1></div></Thumb>
      {C.course.desc && <p className="mt-5 font-serif text-[17px] leading-relaxed text-neutral-800">{C.course.desc}</p>}
      <div className="mt-5 flex items-center gap-4 rounded-2xl border border-line px-5 py-4">
        <div className="flex flex-1 items-center gap-3"><div className="h-2 flex-1 rounded-full bg-neutral-200"><div className="h-2 rounded-full bg-brand" style={{ width: `${total}%` }} /></div><span className="text-[14px] font-semibold">{total}%</span></div>
        {next >= 0 && <button onClick={() => onOpen(next)} className="btn-dark h-10 shrink-0">{resume >= 0 || pct(next) > 0 ? 'Học tiếp' : 'Bắt đầu'}: {FORMATS[C.items[next].type].name}<ArrowRight size={16} /></button>}
      </div>
      {(C.lessons ?? [{ id: null, title: '' }]).map((l, li) => {
        const rows = C.items.map((a, i) => [a, i]).filter(([a]) => l.id == null || a.lessonId === l.id)
        return (
          <section key={l.id ?? 'all'} className="mt-6">
            {l.title && (
              <div className="mb-2 flex items-baseline gap-3">
                <h2 className="flex-1 font-lato text-[18px] font-bold">{l.kind === 'assessment' ? l.title : `Bài ${l.no ?? li + 1}: ${l.title}`}</h2>
                <span className="text-[13px] text-neutral-500">{rows.filter(([, i]) => itemDone(i)).length}/{rows.length} đã xong{lessonMinutes(rows) ? ` · ${lessonMinutes(rows)} phút` : ''}</span>
              </div>
            )}
            <div className="divide-y divide-line rounded-2xl border border-line">{rows.map(([a, i]) => <ItemRow key={a.id} a={a} i={i} onOpen={onOpen} />)}</div>
          </section>
        )
      })}
      {C.skipped?.length > 0 && <div className="mt-4 flex gap-2 rounded-xl bg-neutral-50 px-4 py-3 text-[13px] text-neutral-600"><Info size={15} className="mt-0.5 shrink-0" /><div>{C.skipped.map((s) => <div key={s.title}><b>{s.title}</b>: {s.reason}.</div>)}</div></div>}
      {!lms.connected && <p className="mt-4 text-[12px] text-neutral-400">Đang mở ngoài LMS: tiến độ lưu tạm trên trình duyệt này.</p>}
    </div>
  )
}

function App() {
  const [open, setOpen] = useState(null)
  const [quiz, setQuiz] = useState(false)
  const top = useRef(null)
  const art = useMemo(() => (open == null ? null : { ...C.items[open], progress: { done: state.done[open], percent: pct(open) } }), [open])
  const back = () => { setOpen(null); setQuiz(false) }
  useEffect(() => { if (open != null) lms.setLocation(keyOf(C.items[open])) }, [open])
  useEffect(() => { top.current?.scrollTo(0, 0) }, [open, quiz])
  const ctx = useMemo(() => ({ onQuiz: () => setQuiz(true), onExit: back }), [])
  return (
    <ThemeScope theme={C.course.theme} className="flex h-full flex-col">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-white px-4">
        {open != null && <button className="icon-btn" onClick={() => (quiz ? setQuiz(false) : back())} aria-label="Quay lại"><ChevronLeft size={20} /></button>}
        <span className="truncate text-[15px] font-semibold">{open == null ? C.course.title : art.title}</span>
      </header>
      <div ref={top} className="scroll-thin flex-1 overflow-y-auto bg-white">
        <OfflineCtx.Provider value={ctx}>
          {open == null ? <Home onOpen={setOpen} />
            : quiz && art.offlineQuiz ? <OfflineQuiz art={art} onBack={() => setQuiz(false)} onDone={(score) => { state.quiz[open] = Math.max(state.quiz[open] ?? 0, Math.round(score)); persist() }} />
              : <Player key={open} art={art} />}
        </OfflineCtx.Provider>
      </div>
    </ThemeScope>
  )
}

createRoot(document.getElementById('root')).render(
  <StrictMode><QueryClientProvider client={queryClient}><StoreProvider><MemoryRouter><App /></MemoryRouter></StoreProvider></QueryClientProvider></StrictMode>,
)
