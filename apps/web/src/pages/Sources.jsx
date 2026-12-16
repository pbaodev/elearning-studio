import { useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText, Upload, Trash2, RefreshCw, RotateCcw, AlertTriangle, Check } from 'lucide-react'
import { useStore } from '../store'
import { Spinner, Modal } from '../ui'
import { api, get, post, del } from '../api'

const ACCEPT = '.pdf,.docx,.pptx,.xlsx,.txt,.md,.png,.jpg,.jpeg'
const STEP_STYLE = {
  done: 'bg-emerald-50 text-emerald-700',
  running: 'bg-sky-50 text-sky-700',
  queued: 'bg-neutral-100 text-neutral-500',
  failed: 'bg-red-50 text-red-700',
  pending: 'bg-neutral-50 text-neutral-400',
}
const UNIT_KIND = { concept: 'Khái niệm', definition: 'Định nghĩa', procedure: 'Quy trình', rule: 'Quy định', fact: 'Dữ kiện', warning: 'Cảnh báo' }
const fmtDate = (d) => (d ? new Date(d).toLocaleString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—')
const pages = (a, b) => (!a ? '' : !b || a === b ? `tr. ${a}` : `tr. ${a}–${b}`)
const busy = (s) => s.status === 'processing' || s.steps.some((x) => x.status === 'running' || x.status === 'queued')
const canRetry = (s) => s.steps.some((x) => x.status === 'failed' || x.warning)

function stepTitle(x) {
  const parts = [x.label]
  if (x.total) parts.push(`${x.done ?? 0}/${x.total}`)
  if (x.chunks != null) parts.push(`${x.chunks} đoạn`)
  if (x.accepted != null) parts.push(`${x.accepted} đơn vị, bỏ ${x.rejected ?? 0} trích dẫn không khớp`)
  if (x.conflicts) parts.push(`${x.conflicts} mâu thuẫn`)
  if (x.warning) parts.push(x.warning)
  if (x.error) parts.push(x.error)
  return parts.join(' · ')
}

/** Các bước xử lý tài liệu: Nhận tệp → Đọc / OCR → … → Đối chiếu */
export function StepChips({ steps }) {
  return (
    <div className="mt-1.5 flex flex-wrap gap-1">
      {steps.map((x) => (
        <span key={x.key} title={stepTitle(x)} className={`flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ${STEP_STYLE[x.status] ?? STEP_STYLE.pending}`}>
          {x.status === 'running' && <Spinner size={10} w={2} />}
          {x.status === 'done' && !x.warning && <Check size={10} />}
          {(x.status === 'failed' || x.warning) && <AlertTriangle size={10} className={x.warning && x.status !== 'failed' ? 'text-amber-600' : ''} />}
          {x.label}{x.status === 'running' && x.progress != null && x.progress < 100 ? ` ${x.progress}%` : ''}
        </span>
      ))}
    </div>
  )
}

function StatusCell({ s }) {
  if (s.status === 'ready') return <span className="text-emerald-700">Sẵn sàng</span>
  if (s.status === 'processing') return <span className="flex items-center gap-1.5 text-neutral-500"><Spinner size={14} w={2} />Đang xử lý</span>
  return <span className="text-red-600" title={s.error}>Lỗi: {s.error}</span>
}

function Quote({ u, label }) {
  return (
    <div className="flex-1 rounded-lg border border-line p-3">
      <div className="text-[12px] font-semibold text-sky-700">{label} · {u.sourceName} · {u.section}{u.pageStart ? ` · ${pages(u.pageStart, u.pageEnd)}` : ''}</div>
      <p className="mt-1 text-[14px] text-neutral-800">“{u.quote}”</p>
    </div>
  )
}

function Conflicts() {
  const { say } = useStore()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['source-conflicts'], queryFn: () => get('/sources/conflicts') })
  const resolve = async (c, choice) => {
    try { await post(`/sources/conflicts/${c.id}/resolve`, { choice }); say('Đã ghi lựa chọn') } catch (e) { say(e.message) }
    qc.invalidateQueries({ queryKey: ['source-conflicts'] })
  }
  if (!q.data?.length) return null
  return (
    <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/40 p-4">
      <div className="flex items-center gap-2 text-[15px] font-semibold text-amber-800"><AlertTriangle size={16} />{q.data.length} chỗ các tài liệu nói khác nhau</div>
      <p className="mt-0.5 text-[13px] text-neutral-600">Chọn nguồn đúng để AI không soạn nội dung theo bản sai.</p>
      {q.data.map((c) => (
        <div key={c.id} className="mt-3 border-t border-amber-200 pt-3">
          {c.note && <div className="text-[13px] font-medium text-neutral-700">{c.note}</div>}
          <div className="mt-2 flex gap-3">{c.a && <Quote u={c.a} label="A" />}{c.b && <Quote u={c.b} label="B" />}</div>
          <div className="mt-2 flex flex-wrap gap-2">
            <button className="btn-ghost h-8 text-[13px]" onClick={() => resolve(c, 'a')}>A đúng</button>
            <button className="btn-ghost h-8 text-[13px]" onClick={() => resolve(c, 'b')}>B đúng</button>
            <button className="btn-ghost h-8 text-[13px]" onClick={() => resolve(c, 'both')}>Cả hai đúng (khác trường hợp)</button>
            <button className="btn-ghost h-8 text-[13px]" onClick={() => resolve(c, 'dismiss')}>Không phải mâu thuẫn</button>
          </div>
        </div>
      ))}
    </div>
  )
}

function Overview({ s }) {
  const warn = s.steps.filter((x) => x.warning || x.error)
  return (
    <div className="text-[14px]">
      <StepChips steps={s.steps} />
      {warn.map((x) => <p key={x.key} className={`mt-2 ${x.error ? 'text-red-600' : 'text-amber-700'}`}>{x.label}: {x.error || x.warning}</p>)}
      {s.summary ? <p className="mt-3 text-neutral-800">{s.summary}</p> : <p className="mt-3 text-neutral-500">Chưa có tóm tắt (bước Tóm tắt chưa xong).</p>}
      {!!s.keywords?.length && <div className="mt-2 flex flex-wrap gap-1">{s.keywords.map((k) => <span key={k} className="chip bg-neutral-100 text-neutral-600">{k}</span>)}</div>}
      {!!s.outline?.length && (
        <div className="mt-4">{s.outline.map((o, i) => (
          <div key={i} className="border-b border-line py-2 last:border-0"><div className="font-medium">{o.title}{o.pages && <span className="ml-2 text-[12px] text-neutral-500">{o.pages}</span>}</div><p className="text-neutral-600">{o.summary}</p></div>
        ))}</div>
      )}
    </div>
  )
}

function SourceDetail({ id, onClose }) {
  const [tab, setTab] = useState('overview')
  const detail = useQuery({ queryKey: ['source', id], queryFn: () => get(`/sources/${id}`), enabled: !!id, refetchInterval: (x) => (x.state.data && busy(x.state.data) ? 2000 : false) })
  const tree = useQuery({ queryKey: ['source-tree', id], queryFn: () => get(`/sources/${id}/structure`), enabled: !!id && tab === 'tree' })
  const units = useQuery({ queryKey: ['source-units', id], queryFn: () => get(`/sources/${id}/units`), enabled: !!id && tab === 'units' })
  const s = detail.data
  const tabs = [['overview', 'Tổng quan'], ['tree', 'Cấu trúc'], ['chunks', `Đoạn${s ? ` (${s.chunks.length})` : ''}`], ['units', 'Kiến thức']]
  return (
    <Modal open={!!id} onClose={onClose} title={s?.name} sub={s && `v${s.version}${s.pages ? ` · ${s.pages} trang` : ''} · ${s.chunks.length} đoạn`} w={820}>
      <div className="mb-3 flex gap-5 border-b border-line">{tabs.map(([k, l]) => <button key={k} onClick={() => setTab(k)} className={`-mb-px border-b-2 pb-2 text-[14px] ${tab === k ? 'border-ink font-semibold' : 'border-transparent text-neutral-500'}`}>{l}</button>)}</div>
      {!s ? <Spinner /> : tab === 'overview' ? <Overview s={s} />
        : tab === 'tree' ? (tree.isLoading ? <Spinner /> : <pre className="max-h-[60vh] overflow-auto whitespace-pre text-[12px] leading-5 text-neutral-700">{tree.data?.outline.join('\n')}</pre>)
          : tab === 'chunks' ? s.chunks.map((c) => (
            <div key={c.id} className="border-b border-line py-3 text-[14px] last:border-0">
              <div className="flex items-center gap-2 text-[12px] font-semibold text-sky-700">{c.section}<span className="font-normal text-neutral-400">~{c.tokens} token</span>{c.hasTable && <span className="chip bg-violet-50 text-violet-700">Bảng</span>}</div>
              <p className="mt-1 whitespace-pre-wrap text-neutral-700">{c.text}</p>
            </div>))
            : units.isLoading ? <Spinner /> : !units.data?.length ? <p className="text-[14px] text-neutral-500">Chưa có đơn vị kiến thức (bước Trích kiến thức chưa xong).</p> : units.data.map((u) => (
              <div key={u.id} className={`border-b border-line py-3 text-[14px] last:border-0 ${u.status !== 'active' ? 'opacity-50' : ''}`}>
                <div className="flex items-center gap-2"><span className="chip bg-emerald-50 text-emerald-700">{UNIT_KIND[u.kind] ?? u.kind}</span><span className="font-medium">{u.title}</span>{u.status === 'superseded' && <span className="chip bg-neutral-100 text-neutral-500">Không dùng (mâu thuẫn)</span>}</div>
                <p className="mt-1 text-neutral-700">{u.body}</p>
                <p className="mt-1 text-[13px] text-neutral-500">“{u.quote}” — {u.section}{u.pageStart ? ` · ${pages(u.pageStart, u.pageEnd)}` : ''}</p>
              </div>))}
    </Modal>
  )
}

export function Sources() {
  const { say, confirmBox } = useStore()
  const qc = useQueryClient()
  const input = useRef(), replaceId = useRef(null)
  const q = useQuery({ queryKey: ['sources'], queryFn: () => get('/sources'), refetchInterval: (x) => ((x.state.data ?? []).some(busy) ? 2000 : false) })
  const [view, setView] = useState(null)
  const refresh = () => { qc.invalidateQueries({ queryKey: ['sources'] }); qc.invalidateQueries({ queryKey: ['source-conflicts'] }) }
  const upload = async (files) => {
    for (const f of files) {
      const form = new FormData(); form.append('file', f)
      try { await api(`/sources${replaceId.current ? `?replace=${replaceId.current}` : ''}`, { method: 'POST', form }); say(replaceId.current ? `Đã tải bản mới của ${f.name}. Các khóa học dùng tài liệu này sẽ báo phần cần cập nhật.` : `Đã tải ${f.name}`) } catch (e) { say(e.message) }
    }
    replaceId.current = null
    refresh()
  }
  const remove = async (s) => { if (!(await confirmBox(`Xóa tài liệu "${s.name}"? Các khóa học đang dùng sẽ mất nguồn này.`, { ok: 'Xóa', danger: true }))) return; await del(`/sources/${s.id}`); refresh() }
  const retry = async (s) => { try { await post(`/sources/${s.id}/retry`); say(`Đang xử lý lại ${s.name}`) } catch (e) { say(e.message) } refresh() }
  return (
    <div className="mt-6">
      <div className="flex items-center"><p className="flex-1 text-[14px] text-neutral-600">Tài liệu nội bộ AI được phép dùng làm nguồn: PDF (cả bản scan), Word, PowerPoint, Excel, TXT, MD. Tải bản mới để hệ thống chỉ ra bài nào cần cập nhật.</p><button className="btn-dark btn-sm h-9" onClick={() => { replaceId.current = null; input.current.click() }}><Upload size={15} />Tải tài liệu</button></div>
      <input ref={input} type="file" hidden multiple accept={ACCEPT} onChange={(e) => { upload([...e.target.files]); e.target.value = '' }} />
      <Conflicts />
      <table className="mt-4 w-full text-[14px]">
        <thead><tr className="border-b border-line text-left text-[13px] text-neutral-500"><th className="py-2 font-medium">Tên</th><th className="font-medium">Phiên bản</th><th className="font-medium">Trạng thái</th><th className="font-medium">Cập nhật</th><th /></tr></thead>
        <tbody>{q.data?.map((s) => (
          <tr key={s.id} className="group border-b border-line align-top">
            <td className="py-3 pr-3">
              <button onClick={() => setView(s.id)} className="flex items-center gap-2 font-medium hover:underline"><FileText size={15} className="text-sky-600" />{s.name}{s.pages ? <span className="font-normal text-neutral-400">{s.pages} trang</span> : null}</button>
              {s.sensitive && <span className="chip mt-1 bg-amber-50 text-amber-700">Có thể chứa dữ liệu nhạy cảm</span>}
              <StepChips steps={s.steps} />
            </td>
            <td className="py-3">v{s.version}</td>
            <td className="py-3"><StatusCell s={s} /></td>
            <td className="py-3 text-neutral-500">{fmtDate(s.updatedAt)}</td>
            <td className="py-3 text-right">
              {canRetry(s) && !busy(s) && <button className="btn-ghost h-8 text-[13px]" onClick={() => retry(s)}><RotateCcw size={14} />Thử lại</button>}
              <span className="opacity-0 group-hover:opacity-100"><button className="btn-ghost h-8 text-[13px]" onClick={() => { replaceId.current = s.id; input.current.click() }}><RefreshCw size={14} />Tải bản mới</button><button className="icon-btn h-8 w-8" onClick={() => remove(s)} aria-label="Xóa"><Trash2 size={15} /></button></span>
            </td>
          </tr>))}</tbody>
      </table>
      <SourceDetail id={view} onClose={() => setView(null)} />
    </div>
  )
}
