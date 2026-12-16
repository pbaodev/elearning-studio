// Slide Workspace: soạn bộ slide độc lập. Giữa là canvas (SlideCanvas dùng chung với Slide trong khóa); bên phải là
// chat AI (lệnh → đề xuất có danh sách thay đổi → Áp dụng / Bỏ), Giao diện (theme, brand kit), Xuất (PDF, PowerPoint).
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Check, Download, MessageSquare, Palette, Play, Plus, Send, StickyNote, AlertTriangle } from 'lucide-react'
import { useStore, uid } from '../store'
import { Spinner, Tip } from '../ui'
import { Editable } from '../edit'
import { get, post, put } from '../api'
import { saveLabel } from '../hooks'
import { Slide } from './SlideKit'
import { SlideCanvas } from './SlideTools'
import { useSlideHistory } from './OtherEditors'
import { SlideDeco, deckDeco, deckStyle } from '../deckTheme'

const SAVE_DELAY = 700

/** Bản sửa tại chỗ của bộ slide, tự lưu kèm rev; máy chủ báo rev cũ (sửa ở nơi khác) thì tải lại */
function useDeck(initial, onStale) {
  const [doc, setDoc] = useState(initial)
  const [saveState, setSave] = useState({ state: 'idle', at: null })
  const pending = useRef(null), timer = useRef(), rev = useRef(initial.rev), stale = useRef(onStale)
  stale.current = onStale
  const flush = useCallback(async () => {
    clearTimeout(timer.current)
    const d = pending.current
    if (!d) return
    pending.current = null
    setSave({ state: 'saving', at: null })
    try {
      const r = await put(`/presentations/${d.id}`, { rev: rev.current, title: d.title, slides: d.slides })
      rev.current = r.rev
      setDoc((cur) => ({ ...cur, rev: r.rev, theme: r.theme }))
      setSave({ state: 'saved', at: new Date() })
    } catch (e) {
      if (e.status === 409) { setSave({ state: 'idle', at: null }); stale.current(e.message); return }
      if (!pending.current) pending.current = d
      const retry = !e.status || e.status >= 500
      setSave({ state: 'error', at: null, error: e.message, retry })
      if (retry) timer.current = setTimeout(flush, 3000)
    }
  }, [])
  const up = useCallback((fn) => {
    setDoc((prev) => { const d = structuredClone(prev); fn(d); pending.current = d; clearTimeout(timer.current); timer.current = setTimeout(flush, SAVE_DELAY); return d })
  }, [flush])
  /** Thay cả bộ slide bằng bản máy chủ trả về (áp dụng đề xuất, đổi theme) */
  const replace = useCallback((p) => { pending.current = null; clearTimeout(timer.current); rev.current = p.rev; setDoc(p) }, [])
  useEffect(() => {
    const before = (e) => { if (pending.current) { flush(); e.preventDefault() } }
    window.addEventListener('beforeunload', before)
    return () => { window.removeEventListener('beforeunload', before); flush() }
  }, [flush])
  return { doc, up, replace, flush, saveState, rev }
}

export function SlideWorkspace({ initial, onReload }) {
  const { say } = useStore()
  const nav = useNavigate()
  const qc = useQueryClient()
  const { doc, up, replace, flush, saveState, rev } = useDeck(initial, (msg) => { say(msg); onReload() })
  const [cur, setCur] = useState(0)
  const [present, setPresent] = useState(false)
  const [panel, setPanel] = useState('ai')
  const hist = useSlideHistory(doc.slides, (snap) => up((d) => { d.slides = snap }))
  const change = (fn) => { hist.record(); up(fn) }
  const s = doc.slides[Math.min(cur, doc.slides.length - 1)]
  const upS = (fn) => change((d) => fn(d.slides[cur]))
  const fresh = (p) => { replace(p); setCur((c) => Math.min(c, p.slides.length - 1)); qc.invalidateQueries({ queryKey: ['presentations'] }) }
  /** Đổi theme / brand kit: ghi ngay (sau khi lưu nốt chỗ đang sửa) để cả bộ slide hiện theo giao diện mới */
  const look = async (body) => {
    await flush()
    try { fresh(await put(`/presentations/${doc.id}`, { rev: rev.current, ...body })) } catch (e) { say(e.message); if (e.status === 409) onReload() }
  }
  useEffect(() => {
    if (!present) return
    const h = (e) => { if (e.key === 'ArrowRight') setCur((c) => Math.min(doc.slides.length - 1, c + 1)); if (e.key === 'ArrowLeft') setCur((c) => Math.max(0, c - 1)); if (e.key === 'Escape') setPresent(false) }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [present, doc.slides.length])
  const deco = deckDeco(doc.theme)
  return (
    <div className="flex h-full flex-col" style={deckStyle(doc.theme)}>
      <SlideDeco.Provider value={deco}>
        <div className="flex items-center gap-3 border-b border-line px-5 py-2.5">
          <button className="grid h-9 w-9 place-items-center rounded-full hover:bg-neutral-100" onClick={() => nav('/library?tab=slides')} aria-label="Về Thư viện"><ArrowLeft size={18} /></button>
          <div className="min-w-0 flex-1"><div className="text-[12px] text-neutral-500">Bộ slide · {saveLabel(saveState)}</div>
            <div className="text-[17px] font-semibold"><Editable value={doc.title} className="block" placeholder="Tên bộ slide" onChange={(v) => up((d) => { d.title = v })} /></div></div>
          <button className="btn-line h-9" onClick={() => setPresent(true)}><Play size={15} />Trình chiếu</button>
        </div>
        <div className="flex min-h-0 flex-1">
          <aside className="scroll-thin w-[220px] shrink-0 overflow-y-auto border-r border-line px-4 py-4">
            <div className="mb-3 flex items-center text-[15px] font-semibold">Slide <span className="ml-2 font-normal text-neutral-500">{doc.slides.length}</span><div className="flex-1" />
              <Tip label="Thêm slide" className="h-8 w-8" onClick={() => { change((d) => d.slides.splice(cur + 1, 0, { id: uid('s'), layout: 'bullets', title: 'Slide mới', items: ['Ý 1', 'Ý 2'], notes: '' })); setCur(cur + 1) }}><Plus size={18} /></Tip></div>
            {doc.slides.map((x, i) => (
              <button key={x.id} onClick={() => setCur(i)} className="mb-3 flex w-full gap-2 text-left">
                <span className="w-5 pt-1 text-[13px] text-neutral-500">{i + 1}</span>
                <div className={`aspect-video flex-1 overflow-hidden rounded-lg border-2 ${cur === i ? 'border-neutral-700' : 'border-line'}`}><Slide s={x} n={i + 1} /></div>
              </button>))}
          </aside>
          <div className="flex min-w-0 flex-1 flex-col bg-neutral-50">
            <div className="scroll-thin flex min-h-0 flex-1 justify-center overflow-y-auto p-6">
              <SlideCanvas key={s.id} aiUrl={`/presentations/${doc.id}/ai-edit`} s={s} n={cur + 1} total={doc.slides.length} upS={upS} roomy
                onUndo={() => hist.undo()} onRedo={() => hist.redo()} canUndo={hist.canUndo} canRedo={hist.canRedo}
                onBgAll={(bg) => change((d) => d.slides.forEach((x) => { if (x.layout === 'cover') return; for (const [k, v] of Object.entries(bg)) { if (v === undefined) delete x[k]; else x[k] = v } }))}
                onFontAll={(font) => change((d) => d.slides.forEach((x) => { if (font) x.font = font; else delete x.font }))}
                onDuplicate={() => { change((d) => d.slides.splice(cur + 1, 0, { ...structuredClone(d.slides[cur]), id: uid('s') })); setCur(cur + 1) }}
                onDelete={doc.slides.length > 1 ? () => { change((d) => d.slides.splice(cur, 1)); setCur(Math.max(0, cur - 1)) } : undefined} />
            </div>
            <div className="border-t border-line bg-white px-6 py-3">
              <div className="flex items-center gap-2 text-[14px] font-semibold"><StickyNote size={15} />Ghi chú người trình bày <span className="font-normal text-neutral-500">Slide {cur + 1}</span></div>
              <div className="mt-1.5 min-h-[44px] text-[14px]"><Editable value={s.notes} multiline className="block min-h-[40px]" placeholder="Lời người trình bày (cũng vào phần Notes khi xuất PowerPoint)" onChange={(v) => upS((x) => { x.notes = v })} /></div>
            </div>
          </div>
          <aside className="flex w-[340px] shrink-0 flex-col border-l border-line bg-white">
            <div className="flex border-b border-line px-2">{[['ai', 'AI', MessageSquare], ['look', 'Giao diện', Palette], ['export', 'Xuất', Download]].map(([k, l, I]) => (
              <button key={k} onClick={() => setPanel(k)} className={`-mb-px flex flex-1 items-center justify-center gap-1.5 border-b-2 py-2.5 text-[14px] ${panel === k ? 'border-ink font-semibold' : 'border-transparent text-neutral-500'}`}><I size={15} />{l}</button>))}</div>
            {panel === 'ai' && <ChatPanel doc={doc} flush={flush} onApplied={fresh} onStale={onReload} />}
            {panel === 'look' && <LookPanel doc={doc} onLook={look} />}
            {panel === 'export' && <ExportPanel doc={doc} flush={flush} />}
          </aside>
        </div>
        {present && <div className="fixed inset-0 z-50 flex flex-col bg-black" onClick={() => setCur((c) => Math.min(doc.slides.length - 1, c + 1))}>
          <div className="flex flex-1 items-center justify-center p-10"><div className="aspect-video w-full max-w-[1200px]"><Slide s={s} n={cur + 1} total={doc.slides.length} /></div></div>
          <div className="flex items-center gap-3 px-6 pb-5 text-[13px] text-white/70"><span>{cur + 1} / {doc.slides.length}</span><span className="flex-1">← → để chuyển · Esc để thoát</span>
            <button onClick={(e) => { e.stopPropagation(); setPresent(false) }} className="rounded-full bg-white/10 px-3 py-1 text-white">Thoát</button></div>
        </div>}
      </SlideDeco.Provider>
    </div>
  )
}

const EXAMPLES = ['đổi slide 2 thành bảng', 'thêm slide về câu hỏi thường gặp', 'chuyển slide 4 lên 2', 'rút còn 6 slide']

function ChatPanel({ doc, flush, onApplied, onStale }) {
  const { say } = useStore()
  const qc = useQueryClient()
  const key = ['presentation-messages', doc.id]
  const q = useQuery({ queryKey: key, queryFn: () => get(`/presentations/${doc.id}/messages`) })
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [q.data?.length])
  // rev đổi (sửa tay, áp dụng đề xuất) thì đề xuất cũ thành "đã cũ"
  useEffect(() => { qc.invalidateQueries({ queryKey: key }) }, [doc.rev]) // eslint-disable-line react-hooks/exhaustive-deps
  const send = async (t = text) => {
    if (t.trim().length < 2) return
    setBusy(true)
    try { await flush(); await post(`/presentations/${doc.id}/commands`, { text: t.trim() }); setText(''); qc.invalidateQueries({ queryKey: key }) } catch (e) { say(e.message) } finally { setBusy(false) }
  }
  const decide = async (m, action) => {
    try {
      await flush()
      const r = await post(`/presentations/${doc.id}/messages/${m.id}/${action}`)
      if (action === 'apply') { onApplied(r); say('Đã áp dụng thay đổi') }
      qc.invalidateQueries({ queryKey: key })
    } catch (e) { say(e.message); if (e.code === 'stale_presentation') onStale(); qc.invalidateQueries({ queryKey: key }) }
  }
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="scroll-thin flex-1 space-y-3 overflow-y-auto px-4 py-4 text-[14px]">
        {!q.data?.length && <div className="rounded-xl bg-neutral-50 p-3 text-neutral-600">Ra lệnh để sửa cả bộ slide. AI đề xuất danh sách thay đổi; chỉ khi bấm <b>Áp dụng</b> bộ slide mới đổi.
          <div className="mt-2 flex flex-wrap gap-1.5">{EXAMPLES.map((x) => <button key={x} onClick={() => send(x)} className="rounded-full border border-line bg-white px-2.5 py-1 text-[12px] hover:bg-neutral-100">{x}</button>)}</div></div>}
        {(q.data ?? []).map((m) => m.role === 'user'
          ? <div key={m.id} className="ml-8 rounded-xl bg-ink px-3 py-2 text-white">{m.text}</div>
          : <div key={m.id} className="mr-4 rounded-xl border border-line px-3 py-2">
            <div>{m.text}</div>
            {m.changes?.length > 0 && <ul className="mt-2 space-y-1 border-t border-line pt-2 text-[13px] text-neutral-700">{m.changes.map((c, i) => <li key={i}>• {c}</li>)}</ul>}
            {m.status === 'proposed' && <div className="mt-2 flex gap-2"><button className="btn-dark h-8 px-3 text-[13px]" onClick={() => decide(m, 'apply')}><Check size={14} />Áp dụng</button><button className="btn-line h-8 px-3 text-[13px]" onClick={() => decide(m, 'discard')}>Bỏ qua</button></div>}
            {m.status === 'stale' && <div className="mt-2 text-[12px] text-amber-700">Bộ slide đã đổi sau đề xuất này, hãy ra lệnh lại.</div>}
            {m.status === 'applied' && <div className="mt-2 text-[12px] text-emerald-700">Đã áp dụng</div>}
            {m.status === 'discarded' && <div className="mt-2 text-[12px] text-neutral-500">Đã bỏ qua</div>}
          </div>)}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send() }}>
        <input className="field flex-1 py-2" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ví dụ: đổi slide 3 thành các bước" disabled={busy} aria-label="Lệnh cho AI" />
        <button className="btn-dark h-10 w-10 justify-center p-0" disabled={busy || text.trim().length < 2} aria-label="Gửi">{busy ? <Spinner size={16} w={2} /> : <Send size={16} />}</button>
      </form>
    </div>
  )
}

function LookPanel({ doc, onLook }) {
  const nav = useNavigate()
  const themes = useQuery({ queryKey: ['slide-themes'], queryFn: () => get('/slide-themes') })
  const kits = useQuery({ queryKey: ['brand-kits'], queryFn: () => get('/brand-kits') })
  return (
    <div className="scroll-thin flex-1 space-y-5 overflow-y-auto px-4 py-4 text-[14px]">
      <div><div className="mb-2 font-semibold">Theme</div>
        <div className="grid grid-cols-2 gap-2">{(themes.data ?? []).map((t) => (
          <button key={t.id} onClick={() => onLook({ themeId: t.id })} className={`rounded-xl border p-2 text-left ${doc.themeId === t.id ? 'border-ink ring-1 ring-ink' : 'border-line hover:bg-neutral-50'}`}>
            <div className="flex h-10 overflow-hidden rounded-md border border-black/5" style={{ background: t.tokens.bg }}><div className="w-1.5" style={{ background: t.tokens.accent }} /><div className="flex-1 px-2 pt-1.5"><div className="h-1.5 w-12 rounded bg-neutral-700" /><div className="mt-1.5 h-1 w-16 rounded bg-neutral-300" /></div></div>
            <div className="mt-1.5 font-medium">{t.name}</div></button>))}</div></div>
      <div><div className="mb-2 flex items-center font-semibold">Brand kit<button className="ml-auto text-[13px] font-normal text-sky-700" onClick={() => nav('/library?tab=brand')}>Quản lý</button></div>
        <div className="space-y-2">
          <button onClick={() => onLook({ clearBrandKit: true })} className={`w-full rounded-xl border px-3 py-2 text-left ${!doc.brandKitId ? 'border-ink ring-1 ring-ink' : 'border-line hover:bg-neutral-50'}`}>Không dùng brand kit<div className="text-[12px] text-neutral-500">Màu và font theo theme</div></button>
          {(kits.data ?? []).map((b) => (
            <button key={b.id} onClick={() => onLook({ brandKitId: b.id })} className={`flex w-full items-center gap-3 rounded-xl border px-3 py-2 text-left ${doc.brandKitId === b.id ? 'border-ink ring-1 ring-ink' : 'border-line hover:bg-neutral-50'}`}>
              <span className="h-6 w-6 shrink-0 rounded-full border border-black/10" style={{ background: b.accent }} />
              <span className="min-w-0 flex-1"><span className="block truncate font-medium">{b.name}{b.isDefault && <span className="ml-1.5 text-[12px] font-normal text-neutral-500">mặc định</span>}</span><span className="block truncate text-[12px] text-neutral-500">{b.footer || 'Không có chữ chân slide'}</span></span></button>))}
          {kits.data && !kits.data.length && <p className="text-[13px] text-neutral-500">Công ty chưa có brand kit.</p>}
        </div>
        <p className="mt-2 text-[12px] text-neutral-500">Brand kit đè màu nhấn và bộ font của theme, thêm logo và chữ chân slide. Đổi ở đây thì cả bộ slide đổi theo, cả khi xuất.</p></div>
    </div>
  )
}

function ExportPanel({ doc, flush }) {
  const check = useQuery({ queryKey: ['presentation-export', doc.id, doc.rev], queryFn: () => get(`/presentations/${doc.id}/export/check`) })
  const href = (fmt) => `/api/presentations/${doc.id}/export/${fmt}`
  return (
    <div className="scroll-thin flex-1 space-y-4 overflow-y-auto px-4 py-4 text-[14px]">
      <a href={href('pdf')} onClick={() => flush()} className="card flex items-center gap-3 p-3 hover:bg-neutral-50"><Download size={18} /><span><span className="block font-semibold">PDF</span><span className="block text-[12px] text-neutral-500">Giống hệt slide trên canvas, mỗi trang một slide 16:9</span></span></a>
      <a href={href('pptx')} onClick={() => flush()} className="card flex items-center gap-3 p-3 hover:bg-neutral-50"><Download size={18} /><span><span className="block font-semibold">PowerPoint (.pptx)</span><span className="block text-[12px] text-neutral-500">Chữ thật, sửa được trong PowerPoint / Keynote; ghi chú vào Notes</span></span></a>
      {check.data?.pptx?.length > 0 && <div className="rounded-xl bg-amber-50 p-3 text-[13px] text-amber-800"><div className="mb-1 flex items-center gap-1.5 font-semibold"><AlertTriangle size={14} />Lưu ý khi xuất PowerPoint</div>
        <ul className="space-y-1">{check.data.pptx.map((w, i) => <li key={i}>• {w}</li>)}</ul></div>}
    </div>
  )
}
