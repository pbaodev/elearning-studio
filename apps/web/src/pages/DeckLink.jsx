// Slide item trong khóa tham chiếu một bộ slide độc lập: item giữ bản chụp slide (version cùng khóa) và ghi bộ slide gốc.
// Bộ slide gốc sửa sau đó thì item báo "có bản mới", người soạn bấm cập nhật khi muốn.
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ExternalLink, Link2, Presentation, RefreshCw, Unlink } from 'lucide-react'
import { useStore } from '../store'
import { Modal, Spinner } from '../ui'
import { del, get, post } from '../api'

export function DeckLinkButton({ art, onChanged }) {
  const [open, setOpen] = useState(false)
  const ref = art.presentation
  const src = useQuery({ queryKey: ['presentation', ref?.id], queryFn: () => get(`/presentations/${ref.id}`), enabled: !!ref, retry: false })
  const newer = !!ref && !!src.data && src.data.rev !== ref.rev
  return (
    <>
      <button onClick={() => setOpen(true)} className="mr-1 flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-line px-3 py-1.5 text-[13px] font-semibold">
        <Presentation size={15} className="text-orange-600" />{ref ? 'Bộ slide gốc' : 'Bộ slide'}{newer && <span className="h-2 w-2 rounded-full bg-amber-500" title="Bộ slide gốc có bản mới" />}</button>
      {open && <DeckLinkModal art={art} source={src.data} missing={!!src.error} newer={newer} onClose={() => setOpen(false)} onChanged={onChanged} />}
    </>
  )
}

function DeckLinkModal({ art, source, missing, newer, onClose, onChanged }) {
  const { say } = useStore()
  const nav = useNavigate()
  const ref = art.presentation
  const [busy, setBusy] = useState(false)
  const decks = useQuery({ queryKey: ['presentations'], queryFn: () => get('/presentations'), enabled: !ref })
  const act = async (fn, msg) => {
    setBusy(true)
    try { const r = await fn(); say(msg); onChanged(); onClose(); return r } catch (e) { say(e.message) } finally { setBusy(false) }
  }
  const ready = (decks.data ?? []).filter((p) => p.status === 'ready' && p.slideCount)
  return (
    <Modal open onClose={onClose} w={560} title="Bộ slide gốc" sub="Slide item giữ bản chụp các slide (xuất bản, review, SCORM dùng bản này). Bộ slide gốc soạn và xuất PDF / PowerPoint riêng ngoài khóa.">
      {ref ? <div className="space-y-3 text-[14px]">
        <div className="flex items-center gap-3 rounded-xl border border-line p-3"><Link2 size={18} /><div className="min-w-0 flex-1"><div className="truncate font-semibold">{source?.title ?? ref.title}</div>
          <div className="text-[13px] text-neutral-500">{missing ? 'Bộ slide gốc đã bị xóa' : newer ? 'Bộ slide gốc có bản mới hơn bản trong item' : 'Item đang giống bản mới nhất của bộ slide gốc'}</div></div>
          {!missing && <button className="btn-line h-9" onClick={() => nav(`/slides/${ref.id}`)}><ExternalLink size={14} />Mở</button>}</div>
        {newer && <button className="btn-dark h-10 w-full justify-center" disabled={busy} onClick={() => act(() => post(`/artifacts/${art.id}/presentation/sync`), 'Đã cập nhật slide theo bộ slide gốc')}>
          <RefreshCw size={15} />Cập nhật từ bộ slide gốc (thay slide hiện có của item)</button>}
        <button className="btn-line h-10 w-full justify-center" disabled={busy} onClick={() => act(() => del(`/artifacts/${art.id}/presentation`), 'Đã bỏ liên kết, slide của item giữ nguyên')}><Unlink size={15} />Bỏ liên kết</button>
      </div> : <div className="space-y-4 text-[14px]">
        <button className="card flex w-full items-center gap-3 p-3 text-left hover:bg-neutral-50" disabled={busy} onClick={async () => { const p = await act(() => post(`/artifacts/${art.id}/presentation/extract`), 'Đã tạo bộ slide độc lập từ item'); if (p) nav(`/slides/${p.id}`) }}>
          <Presentation size={18} /><span><span className="block font-semibold">Tách thành bộ slide độc lập</span><span className="block text-[12px] text-neutral-500">Dùng lại ngoài khóa, xuất PDF / PowerPoint, đổi theme và brand kit</span></span></button>
        <div><div className="mb-1 font-medium">Hoặc dùng một bộ slide có sẵn</div>
          <div className="max-h-[220px] divide-y divide-line overflow-y-auto rounded-xl border border-line">
            {decks.isLoading && <div className="p-3"><Spinner size={18} w={2} /></div>}
            {decks.data && !ready.length && <div className="p-3 text-neutral-500">Chưa có bộ slide nào soạn xong.</div>}
            {ready.map((p) => <button key={p.id} disabled={busy} className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-neutral-50"
              onClick={() => { if (confirm(`Thay ${art.slides.length} slide hiện có của item bằng ${p.slideCount} slide của "${p.title}"?`)) act(() => post(`/artifacts/${art.id}/presentation`, { presentationId: p.id }), 'Đã dùng bộ slide cho item') }}>
              <span className="flex-1 truncate">{p.title}</span><span className="text-[13px] text-neutral-500">{p.slideCount} slide</span></button>)}
          </div></div>
      </div>}
    </Modal>
  )
}
