import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowUp, Check, ChevronDown, Clock, Plus, Send, Sparkles, Target, Trash2, X } from 'lucide-react'
import { useStore } from '../store'
import { FORMATS } from '../data'
import { FormatIcon, Spinner } from '../ui'
import { Editable } from '../edit'
import { api, get, post } from '../api'
import { BottomBar, KitHeader } from './KitFlow'

/** Plan workspace: trái là chat (câu hỏi lại + lệnh → đề xuất thay đổi), phải là canvas kế hoạch (bài, mục tiêu, item, thời lượng).
 * Kế hoạch là nguồn sự thật; đề xuất của AI chỉ ghi vào khi bấm Áp dụng. */

const PLAN_TYPES = ['text', 'deck', 'video', 'scenario', 'exam']
const BLOOM = { remember: 'Nhớ', understand: 'Hiểu', apply: 'Áp dụng', analyze: 'Phân tích', evaluate: 'Đánh giá', create: 'Sáng tạo' }
const DEFAULT_MINUTES = { text: 8, deck: 6, video: 5, scenario: 6, exam: 5 }
const DURATIONS = [30, 45, 60, 90]
const SUGGESTIONS = ['Thêm bài thực hành', 'Rút còn 45 phút', 'Gộp bài 1 và 2']
const SAVE_DELAY = 700
const MAX_LESSONS = 12
const uid = (p) => `${p}-${Math.random().toString(16).slice(2, 10)}`
const putPlan = (id, body) => api(`/kits/${id}/plan`, { method: 'PUT', body })

function TargetBadge({ total, target, ok }) {
  const cls = ok ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'
  return <span className={`chip ${cls}`}><Clock size={13} />{total} / {target} phút{!ok && total > 0 ? ' · lệch quá 20%' : ''}</span>
}

function Clarify({ id, clarify, onDone }) {
  const [answers, setAnswers] = useState({})
  const { say } = useStore()
  const pending = clarify?.done ? [] : clarify?.questions ?? []
  if (!pending.length) return null
  const send = async (skip) => {
    try { onDone(await post(`/kits/${id}/clarify`, { answers, skip })) } catch (e) { say(e.message) }
  }
  return (
    <div className="rounded-2xl border border-violet-200 bg-violet-50/60 p-4">
      <div className="flex items-center gap-2 text-[14px] font-semibold"><Sparkles size={15} className="text-violet-600" />AI cần thêm thông tin</div>
      {pending.map((q) => (
        <div key={q.id} className="mt-3">
          <div className="text-[14px]">{q.q}</div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {q.options.map((o) => (
              <button key={o} type="button" onClick={() => setAnswers((a) => ({ ...a, [q.id]: o }))}
                className={`rounded-full border px-3 py-1 text-[13px] ${answers[q.id] === o ? 'border-ink bg-ink text-white' : 'border-line bg-white hover:bg-neutral-50'}`}>{o}</button>
            ))}
          </div>
          <input className="field mt-1.5 py-1.5 text-[13px]" placeholder="Hoặc tự trả lời" value={q.options.includes(answers[q.id]) ? '' : answers[q.id] ?? ''}
            onChange={(e) => setAnswers((a) => ({ ...a, [q.id]: e.target.value }))} />
        </div>
      ))}
      <div className="mt-3 flex justify-end gap-2">
        <button className="btn-line h-8 px-3 text-[13px]" onClick={() => send(true)}>Bỏ qua</button>
        <button className="btn-dark h-8 px-3 text-[13px]" disabled={!Object.values(answers).some((v) => v?.trim())} onClick={() => send(false)}>Trả lời</button>
      </div>
    </div>
  )
}

const STATUS = { applied: ['Đã áp dụng', 'text-emerald-700'], discarded: ['Đã bỏ qua', 'text-neutral-500'], stale: ['Kế hoạch đã đổi, gửi lại lệnh', 'text-amber-700'] }

function Message({ m, onApply, onDiscard, busy }) {
  if (m.role === 'user') return <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-ink px-3.5 py-2 text-[14px] text-white">{m.text}</div>
  return (
    <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-line bg-white px-3.5 py-2.5 text-[14px]">
      <p>{m.text}</p>
      {m.changes?.length > 0 && (
        <ul className="mt-2 space-y-1 border-l-2 border-violet-300 pl-3 text-[13px] text-neutral-700">{m.changes.map((c) => <li key={c}>{c}</li>)}</ul>
      )}
      {m.status === 'proposed' && (
        <div className="mt-2.5 flex gap-2">
          <button className="btn-dark h-8 px-3 text-[13px]" disabled={busy} onClick={() => onApply(m.id)}><Check size={14} />Áp dụng</button>
          <button className="btn-line h-8 px-3 text-[13px]" disabled={busy} onClick={() => onDiscard(m.id)}><X size={14} />Bỏ qua</button>
        </div>
      )}
      {STATUS[m.status] && <div className={`mt-2 text-[12px] font-medium ${STATUS[m.status][1]}`}>{STATUS[m.status][0]}</div>}
    </div>
  )
}

function Chat({ id, plan, onPlan, onClarified }) {
  const qc = useQueryClient()
  const { say } = useStore()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  const msgs = plan.messages ?? []
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [msgs.length])
  const run = async (fn) => {
    setBusy(true)
    try { await fn() } catch (e) { say(e.message); qc.invalidateQueries({ queryKey: ['plan', id] }) } finally { setBusy(false) }
  }
  const send = (t) => run(async () => {
    const r = await post(`/kits/${id}/plan/commands`, { text: t })
    setText('')
    onPlan({ ...plan, messages: r.messages })
  })
  const apply = (mid) => run(async () => onPlan(await post(`/kits/${id}/plan/messages/${mid}/apply`), true))
  const discard = (mid) => run(async () => onPlan(await post(`/kits/${id}/plan/messages/${mid}/discard`)))
  return (
    <section className="flex h-[calc(100vh-56px-48px-72px)] flex-col border-r border-line bg-neutral-50/60">
      <div className="flex-1 space-y-3 overflow-y-auto px-5 py-5">
        <Clarify id={id} clarify={plan.clarify} onDone={(p) => { onPlan(p, true); onClarified(p) }} />
        {!msgs.length && <p className="text-[14px] text-neutral-600">Ra lệnh để AI sửa kế hoạch. AI đề xuất thay đổi, bạn xem rồi mới áp dụng.</p>}
        {msgs.map((m) => <Message key={m.id} m={m} busy={busy} onApply={apply} onDiscard={discard} />)}
        {busy && <div className="flex items-center gap-2 text-[13px] text-neutral-500"><Spinner size={16} w={2} />AI đang xử lý…</div>}
        <div ref={end} />
      </div>
      <div className="border-t border-line bg-white p-3">
        <div className="mb-2 flex flex-wrap gap-1.5">{SUGGESTIONS.map((s) => <button key={s} type="button" disabled={busy} onClick={() => send(s)} className="rounded-full border border-line px-2.5 py-1 text-[12px] hover:bg-neutral-50">{s}</button>)}</div>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim().length >= 2) send(text.trim()) }}>
          <input className="field flex-1 py-2 text-[14px]" placeholder="Ví dụ: thêm bài thực hành rollback" value={text} onChange={(e) => setText(e.target.value)} disabled={busy} />
          <button className="btn-dark h-10 w-10 justify-center p-0" disabled={busy || text.trim().length < 2} aria-label="Gửi"><Send size={16} /></button>
        </form>
      </div>
    </section>
  )
}

function ItemRow({ item, onChange, onRemove }) {
  return (
    <div className="group/i flex items-center gap-2.5 rounded-lg border border-line px-2.5 py-1.5">
      <FormatIcon type={item.type} size={24} r={6} />
      <select aria-label="Dạng item" className="rounded border-0 bg-transparent text-[12px] text-neutral-600" value={item.type}
        onChange={(e) => onChange({ ...item, type: e.target.value })}>
        {PLAN_TYPES.map((k) => <option key={k} value={k}>{FORMATS[k].name}</option>)}
      </select>
      <Editable value={item.title} className="block min-w-0 flex-1 text-[14px]" placeholder="Tên item" onChange={(v) => onChange({ ...item, title: v })} />
      <input aria-label="Số phút" type="number" min={1} max={240} className="w-14 rounded border border-line px-1.5 py-0.5 text-right text-[13px]" value={item.minutes}
        onChange={(e) => onChange({ ...item, minutes: Math.max(1, Number(e.target.value) || 1) })} />
      <span className="text-[12px] text-neutral-500">phút</span>
      <button onClick={onRemove} className="icon-btn h-7 w-7 opacity-0 group-hover/i:opacity-100" title="Bỏ item"><Trash2 size={14} /></button>
    </div>
  )
}

function Lesson({ s, i, n, units, onChange, onMove, onRemove }) {
  const set = (patch) => onChange({ ...s, ...patch })
  const setItem = (j, it) => set({ plan: s.plan.map((x, k) => (k === j ? it : x)) })
  const addItem = () => {
    const at = s.plan.findIndex((x) => x.type === 'exam')
    const item = { id: uid('p'), type: 'text', title: 'Bài đọc mới', purpose: '', minutes: DEFAULT_MINUTES.text, objectiveIds: s.objectives.map((o) => o.id) }
    set({ plan: at < 0 ? [...s.plan, item] : [...s.plan.slice(0, at), item, ...s.plan.slice(at)] })
  }
  const minutes = s.plan.reduce((a, x) => a + (Number(x.minutes) || 0), 0)
  const cited = s.unitIds.map((u) => units[u]).filter(Boolean)
  return (
    <div className="card group/l p-5">
      <div className="flex items-start gap-3">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-ink text-[15px] font-semibold text-white">{String(i + 1).padStart(2, '0')}</span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <Editable value={s.t} className="block flex-1 text-[17px] font-semibold" placeholder={`Tên bài ${i + 1}`} onChange={(v) => set({ t: v })} />
            <span className="text-[13px] text-neutral-500">{minutes} phút</span>
            <span className="flex opacity-0 transition group-hover/l:opacity-100">
              <button disabled={i === 0} onClick={() => onMove(-1)} className="icon-btn h-7 w-7 disabled:opacity-30" title="Lên"><ArrowUp size={15} /></button>
              <button disabled={i === n - 1} onClick={() => onMove(1)} className="icon-btn h-7 w-7 disabled:opacity-30" title="Xuống"><ChevronDown size={15} /></button>
              <button disabled={n === 1} onClick={onRemove} className="icon-btn h-7 w-7 disabled:opacity-30" title="Xóa bài"><Trash2 size={15} /></button>
            </span>
          </div>
          <Editable value={s.summary} className="mt-0.5 block text-[14px] text-neutral-600" placeholder="Tóm tắt bài" onChange={(v) => set({ summary: v })} />
          <div className="mt-3">
            <div className="flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-wide text-neutral-500"><Target size={13} />Mục tiêu</div>
            {!s.objectives.length && <p className="mt-1 text-[13px] text-amber-700">Chưa có mục tiêu</p>}
            {s.objectives.map((o, j) => (
              <div key={o.id ?? j} className="mt-1 flex items-start gap-2 text-[14px]">
                <select aria-label="Mức Bloom" className="rounded border-0 bg-violet-50 px-1 text-[12px] text-violet-700" value={o.bloom ?? 'understand'}
                  onChange={(e) => set({ objectives: s.objectives.map((x, k) => (k === j ? { ...x, bloom: e.target.value } : x)) })}>
                  {Object.entries(BLOOM).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <Editable value={o.text} className="block flex-1" placeholder="Người học làm được gì" onChange={(v) => set({ objectives: s.objectives.map((x, k) => (k === j ? { ...x, text: v } : x)) })} />
                {!o.unitIds?.length && units && Object.keys(units).length > 0 && !s.unitIds.length && <span className="chip bg-amber-50 text-amber-700">Chưa có căn cứ</span>}
              </div>
            ))}
            <button className="mt-1 text-[13px] text-neutral-500 hover:text-ink" onClick={() => set({ objectives: [...s.objectives, { id: uid('o'), text: '', bloom: 'apply', unitIds: [] }] })}>+ Thêm mục tiêu</button>
          </div>
          <div className="mt-3 space-y-1.5">
            {s.plan.map((it, j) => <ItemRow key={it.id ?? j} item={it} onChange={(x) => setItem(j, x)} onRemove={() => set({ plan: s.plan.filter((_, k) => k !== j) })} />)}
            <button className="text-[13px] text-neutral-500 hover:text-ink" onClick={addItem}>+ Thêm item</button>
          </div>
          {cited.length > 0 && (
            <details className="mt-3 text-[13px] text-neutral-600">
              <summary className="cursor-pointer">{cited.length} đơn vị kiến thức làm căn cứ</summary>
              <ul className="mt-1 space-y-0.5 pl-4">{cited.map((u) => <li key={u.id}>· {u.title} <span className="text-neutral-400">({u.sourceName}{u.section ? ` · ${u.section}` : ''})</span></li>)}</ul>
            </details>
          )}
        </div>
      </div>
    </div>
  )
}

function Canvas({ id, plan, onSaved, flushRef }) {
  const { say } = useStore()
  const [draft, setDraft] = useState(plan.outline.sections)
  const [target, setTarget] = useState(plan.targetMinutes)
  const timer = useRef(null)
  useEffect(() => () => clearTimeout(timer.current), [])
  const units = Object.fromEntries((plan.units ?? []).map((u) => [u.id, u]))
  const save = (sections, minutes) => {
    setDraft(sections); setTarget(minutes)
    clearTimeout(timer.current)
    const write = async () => {
      flushRef.current = null
      try { onSaved(await putPlan(id, { sections: sections.filter((s) => s.t.trim()), targetMinutes: minutes })) } catch (e) { say(e.message); throw e }
    }
    // Duyệt kế hoạch gọi flush để ghi ngay bản đang chờ lưu
    flushRef.current = () => { clearTimeout(timer.current); return write() }
    timer.current = setTimeout(() => write().catch(() => {}), SAVE_DELAY)
  }
  const setLesson = (i, s) => save(draft.map((x, k) => (k === i ? s : x)), target)
  const move = (i, d) => { const x = [...draft]; const [y] = x.splice(i, 1); x.splice(i + d, 0, y); save(x, target) }
  const add = () => save([...draft, { id: uid('l'), t: 'Bài mới', summary: '', items: [], unitIds: [], objectives: [], plan: [{ id: uid('p'), type: 'text', title: 'Bài đọc', purpose: '', minutes: DEFAULT_MINUTES.text, objectiveIds: [] }] }], target)
  const total = draft.reduce((a, s) => a + s.plan.reduce((b, x) => b + (Number(x.minutes) || 0), 0), 0)
  const ok = Math.abs(total - target) <= target * 0.2
  const unassigned = (plan.outline.unassigned ?? []).map((u) => units[u]).filter(Boolean)
  return (
    <section className="h-[calc(100vh-56px-48px-72px)] overflow-y-auto px-8 py-6">
      <div className="mx-auto max-w-[860px]">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-[24px] font-semibold">Kế hoạch khóa</h2>
          <TargetBadge total={total} target={target} ok={ok} />
          <span className="ml-auto flex items-center gap-1.5 text-[13px] text-neutral-600">Thời lượng mục tiêu
            {DURATIONS.map((m) => <button key={m} onClick={() => save(draft, m)} className={`rounded-full border px-2.5 py-0.5 ${m === target ? 'border-ink bg-ink text-white' : 'border-line hover:bg-neutral-50'}`}>{m}′</button>)}
          </span>
        </div>
        {(plan.outline.warnings ?? []).length > 0 && (
          <div className="mt-4 space-y-1.5">{plan.outline.warnings.map((w) => <div key={w} className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-[13px] text-amber-900"><AlertTriangle size={15} className="mt-0.5 shrink-0 text-amber-600" />{w}</div>)}</div>
        )}
        <div className="mt-5 space-y-3">
          {draft.map((s, i) => <Lesson key={s.id ?? i} s={s} i={i} n={draft.length} units={units} onChange={(x) => setLesson(i, x)} onMove={(d) => move(i, d)} onRemove={() => save(draft.filter((_, k) => k !== i), target)} />)}
          {draft.length < MAX_LESSONS && <button onClick={add} className="card flex w-full items-center gap-2 px-5 py-3.5 text-[15px] font-medium text-neutral-600 hover:bg-neutral-50"><Plus size={16} />Thêm bài học</button>}
        </div>
        {unassigned.length > 0 && (
          <div className="card mt-5 p-4 text-[13px]">
            <div className="font-semibold">Kiến thức chưa thuộc bài nào ({unassigned.length})</div>
            <ul className="mt-1 space-y-0.5 text-neutral-600">{unassigned.slice(0, 20).map((u) => <li key={u.id}>· {u.title} <span className="text-neutral-400">({u.sourceName})</span></li>)}</ul>
          </div>
        )}
      </div>
    </section>
  )
}

export function KitPlan() {
  const { id } = useParams(); const nav = useNavigate()
  const qc = useQueryClient()
  const { say } = useStore()
  const [busy, setBusy] = useState(false)
  const kit = useQuery({ queryKey: ['kit', id], queryFn: () => get(`/kits/${id}`) })
  const q = useQuery({ queryKey: ['plan', id], queryFn: () => get(`/kits/${id}/plan`) })
  const [rev, setRev] = useState(0)
  const flushRef = useRef(null)
  if (q.error) return <div className="p-10">{q.error.message}</div>
  if (!q.data || !kit.data) return <div className="grid h-full place-items-center"><Spinner /></div>
  const plan = q.data
  const sections = plan.outline?.sections ?? []
  // reset: kế hoạch đổi từ phía máy chủ (áp dụng đề xuất, trả lời câu hỏi) thì canvas nạp lại
  const onPlan = (p, reset) => { qc.setQueryData(['plan', id], p); if (reset) setRev((r) => r + 1) }
  const draftPlan = async () => {
    setBusy(true)
    try { const r = await post(`/kits/${id}/outline`); nav(`/kit/${id}/loading?next=plan`, { state: { jobId: r.jobId } }) } catch (e) { say(e.message); setBusy(false) }
  }
  const approve = async () => {
    setBusy(true)
    try {
      if (flushRef.current) await flushRef.current()
      await post(`/kits/${id}/generate`)
      qc.invalidateQueries({ queryKey: ['kits'] }); qc.invalidateQueries({ queryKey: ['kit', id] })
      nav(`/kit/${id}`)
    } catch (e) { say(e.message); setBusy(false) }
  }
  return (
    <div className="min-h-full">
      <KitHeader kit={kit.data} step={2} />
      <div className="grid grid-cols-[minmax(340px,400px)_1fr]">
        <Chat id={id} plan={plan} onPlan={onPlan} onClarified={(p) => { if (!p.outline?.sections?.length) draftPlan() }} />
        {sections.length
          ? <Canvas key={rev} id={id} plan={plan} flushRef={flushRef} onSaved={(p) => onPlan(p, false)} />
          : <section className="px-8 py-10 text-[15px] text-neutral-600">Chưa có kế hoạch. Trả lời câu hỏi bên trái (nếu có) rồi bấm <b>Lập kế hoạch</b>.</section>}
      </div>
      <BottomBar>
        {sections.length > 0 && <span className="mr-auto text-[14px] text-neutral-600">{sections.length} bài · {plan.totalMinutes} phút</span>}
        <button className="btn-line h-12 px-5" disabled={busy} onClick={draftPlan}>{sections.length ? 'Lập lại kế hoạch' : 'Lập kế hoạch'}</button>
        {sections.length > 0 && <button className="btn-dark h-12 px-6 text-[16px]" disabled={busy} onClick={approve}>{busy ? <Spinner size={18} w={2} /> : <><Sparkles size={18} className="text-violet-300" />Duyệt kế hoạch</>}</button>}
      </BottomBar>
    </div>
  )
}
