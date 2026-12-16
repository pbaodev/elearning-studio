import { useEffect, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, ArrowRight, Info, Trash2, FileText, Plus, Sparkles, Link2, Check, AlertTriangle, RotateCw } from 'lucide-react'
import { useStore } from '../store'
import { FORMATS, LEVELS } from '../data'
import { Logo, FormatIcon, Modal, Segmented, Spinner } from '../ui'
import { Editable, EditableList } from '../edit'
import { useDoc, useJob, saveLabel } from '../hooks'
import { get, post } from '../api'

/** Dạng AI soạn được từ tài liệu nguồn (Thực hành tự viết; Quiz soạn qua Tạo Quiz) */
export const GEN_FORMATS = ['text', 'deck', 'video', 'scenario']
/** Dạng thêm được vào bài như một item (Quiz thêm qua Tạo Quiz) */
export const ITEM_FORMATS = [...GEN_FORMATS, 'guide']
export const useSkills = () => useQuery({ queryKey: ['skills'], queryFn: () => get('/skills'), staleTime: 300_000 }).data ?? []

const KIT_FIELDS = ['title', 'desc', 'audience', 'goals', 'takeaways', 'metrics', 'practice', 'skill', 'level', 'outline', 'sourceIds', 'theme', 'img']
export const kitBody = (k) => Object.fromEntries(KIT_FIELDS.map((f) => [f, f === 'desc' ? k.desc : k[f]]).filter(([, v]) => v !== undefined && v !== null))
export const useKit = (id) => useDoc(['kit', id], `/kits/${id}`, kitBody)

export function KitHeader({ kit, step, saveText }) {
  const nav = useNavigate()
  return (
    <header className="sticky top-0 z-30 bg-white">
      <div className="flex h-14 items-center gap-4 border-b border-line px-6">
        <button onClick={() => nav('/')} aria-label="Trang chủ"><Logo size={26} /></button>
        <span className="text-[17px] font-semibold">{kit.title}</span>
        {saveText && <span className="text-[13px] italic text-neutral-500">{saveText}</span>}
      </div>
      {step && (
        <div className="flex h-12 items-center justify-center gap-4 border-b border-line text-[15px]">
          {['Chi tiết', 'Dàn ý bài học', 'Soạn khóa'].map((s, i) => (
            <span key={s} className="flex items-center gap-4">
              <span className={i === step - 1 ? 'font-medium text-ink' : 'text-neutral-500'}>{s}</span>
              {i < 2 && <ChevronRight size={16} className="text-neutral-400" />}
            </span>
          ))}
        </div>
      )}
    </header>
  )
}

export function BottomBar({ children }) {
  return <div className="fixed bottom-0 left-0 right-0 z-30 flex h-[72px] items-center justify-end gap-2 border-t border-line bg-white px-5">{children}</div>
}

const STEPS = {
  details: ['Đọc tài liệu nguồn', 'Viết mục tiêu và đối tượng', 'Hoàn tất'],
  outline: ['Tìm đoạn nguồn liên quan', 'Lập dàn ý các bài học', 'Hoàn tất'],
}

/** Màn chờ AI: theo dõi job thật, xong thì sang bước tiếp */
export function KitLoading() {
  const { id } = useParams(); const nav = useNavigate()
  const loc = useLocation()
  const qc = useQueryClient()
  const next = new URLSearchParams(loc.search).get('next') ?? 'details'
  const kit = useQuery({ queryKey: ['kit', id], queryFn: () => get(`/kits/${id}`) })
  const jobId = loc.state?.jobId ?? kit.data?.job
  const job = useJob(jobId, {
    onDone: async (j) => {
      if (j.status !== 'done') return
      await qc.invalidateQueries({ queryKey: ['kit', id] })
      nav(`/kit/${id}/${next}`, { replace: true })
    },
  })
  // Không còn việc đang chạy (vd. tải lại trang sau khi xong): đi thẳng
  useEffect(() => { if (kit.data && !jobId) nav(`/kit/${id}/${next}`, { replace: true }) }, [kit.data, jobId, id, next, nav])
  const steps = STEPS[next] ?? STEPS.details
  const p = job?.progress ?? 5
  const at = p >= 100 ? steps.length : p >= 40 ? 1 : 0
  const retry = async () => {
    const r = next === 'outline' ? await post(`/kits/${id}/outline`) : null
    if (r) nav(`/kit/${id}/loading?next=outline`, { replace: true, state: { jobId: r.jobId } })
  }
  return (
    <div className="grid h-full place-items-start justify-center pt-[14vh]">
      <div className="w-[480px]">
        {job?.status === 'failed' ? (
          <div className="text-center">
            <AlertTriangle size={44} className="mx-auto text-red-500" />
            <h2 className="mt-4 text-[22px] font-semibold">AI chưa soạn xong</h2>
            <p className="mt-2 text-[15px] text-neutral-600">{job.error || 'Có lỗi khi gọi AI.'}</p>
            <div className="mt-5 flex justify-center gap-3">
              <button className="btn-line" onClick={() => nav(`/kit/${id}/details`)}>Sửa chi tiết thủ công</button>
              {next === 'outline' && <button className="btn-dark" onClick={retry}><RotateCw size={16} />Thử lại</button>}
            </div>
          </div>
        ) : <>
          <div className="text-center"><Spinner size={56} w={3} /></div>
          <h2 className="mt-6 text-center text-[22px] font-semibold">{next === 'outline' ? 'Đang lập dàn ý các bài học…' : 'Đang soạn chi tiết khóa học…'}</h2>
          <p className="mt-2 text-center text-[15px] text-neutral-600">{job?.message || kit.data?.title}</p>
          <div className="mt-6 h-1.5 rounded-full bg-neutral-100"><div className="h-1.5 rounded-full bg-ink transition-all duration-500" style={{ width: `${Math.max(p, 6)}%` }} /></div>
          <div className="mt-6 space-y-2.5">
            {(kit.data?.sources?.length ? [`Đọc ${kit.data.sources.map((s) => s.name).join(', ')}`, ...steps.slice(1)] : steps).map((x, j) => (
              <div key={x} className={`flex items-center gap-3 text-[15px] transition ${j > at ? 'opacity-30' : ''}`}>
                {j < at ? <span className="grid h-5 w-5 place-items-center rounded-full bg-emerald-500 text-white"><Check size={13} /></span> : j === at ? <Spinner size={20} w={2} /> : <span className="h-5 w-5 rounded-full border-2 border-neutral-300" />}
                {x}
              </div>
            ))}
          </div>
        </>}
      </div>
    </div>
  )
}

/** Thêm Learning Item vào một bài: AI đặt tên và mục đích theo hướng dẫn rồi soạn từ tài liệu nguồn, hoặc tạo item trống để tự viết */
export function AddArtifact({ open, onClose, onAdd, initial = 'deck', kitId }) {
  const [type, setType] = useState(initial)
  const [picking, setPicking] = useState(false)
  const [txt, setTxt] = useState('')
  const [busy, setBusy] = useState(false)
  const { say } = useStore()
  useEffect(() => { setType(initial); setTxt(''); setPicking(false); setBusy(false) }, [initial, open])
  const f = FORMATS[type]
  const canAi = GEN_FORMATS.includes(type)
  const add = async () => {
    setBusy(true)
    try { onAdd({ ...(await post(`/kits/${kitId}/plan-item`, { type, instruction: txt })), ai: true }) } catch (e) { say(e.message); setBusy(false) }
  }
  const blank = () => onAdd({ type, title: txt.trim().split('\n')[0].slice(0, 200) || f.name, summary: '', ai: false })
  return (
    <Modal open={open} onClose={onClose} title="Thêm Learning Item" sub="Mỗi item là một hoạt động cùng cấp trong bài, bổ sung cho các item khác chứ không lặp lại." w={480}
      footer={<><button className="btn-line h-10" disabled={busy} onClick={blank}>Tạo trống để tự viết</button>{canAi && <button className="btn-dark h-10" disabled={txt.trim().length < 3 || busy} onClick={add}>{busy ? <Spinner size={18} w={2} /> : <><Sparkles size={16} />AI soạn</>}</button>}</>}>
      {picking ? (
        <div className="space-y-1.5">
          {ITEM_FORMATS.map((k) => (
            <button key={k} onClick={() => { setType(k); setPicking(false) }} className={`flex w-full items-center gap-3 rounded-xl border p-3 text-left ${k === type ? 'border-ink' : 'border-line hover:bg-neutral-50'}`}>
              <FormatIcon type={k} size={32} r={8} /><div><div className="font-semibold">{FORMATS[k].name}</div><div className="text-[13px] text-neutral-600">{FORMATS[k].desc}</div></div>
            </button>
          ))}
        </div>
      ) : (
        <div className="flex items-center gap-3 rounded-xl border border-line p-3">
          <FormatIcon type={type} size={34} r={8} />
          <div className="flex-1"><div className="text-[15px] font-semibold">{f.name}</div><div className="text-[13px] text-neutral-600">{f.desc}</div></div>
          <button className="text-[14px] font-medium text-sky-700" onClick={() => setPicking(true)}>Đổi</button>
        </div>
      )}
      <label className="mb-1.5 mt-4 block text-[14px] font-medium">{canAi ? 'Hướng dẫn cho AI (hoặc tên item nếu tạo trống)' : 'Tên item'}</label>
      <textarea className="field h-24 resize-y" maxLength={5000} placeholder={canAi ? 'Mô tả nội dung và mục đích của item' : 'Ví dụ: Tự sao lưu một volume'} value={txt} onChange={(e) => setTxt(e.target.value)} />
      <div className="mt-1 text-right text-[12px] text-neutral-500">{txt.length} / 5.000</div>
    </Modal>
  )
}

const Loading = () => <div className="grid h-full place-items-center"><Spinner /></div>

export function KitDetails() {
  const { id } = useParams(); const nav = useNavigate()
  const { say } = useStore()
  const { doc: kit, up, saveState, flush, error } = useKit(id)
  const skills = useSkills()
  const [busy, setBusy] = useState(false)
  if (error) return <div className="p-10">{error.message}</div>
  if (!kit) return <Loading />
  const toOutline = async () => {
    setBusy(true)
    try { await flush(); const r = await post(`/kits/${id}/outline`); nav(`/kit/${id}/loading?next=outline`, { state: { jobId: r.jobId } }) } catch (e) { say(e.message); setBusy(false) }
  }

  return (
    <div className="min-h-full pb-28">
      <KitHeader kit={kit} step={1} saveText={saveLabel(saveState)} />
      <div className="grid grid-cols-[minmax(380px,460px)_1fr]">
        <section className="border-r border-line px-6 py-6">
          <span className="grid h-8 w-8 place-items-center rounded-full bg-sky-600 text-[15px] font-semibold text-white">1</span>
          <h2 className="mt-4 text-[28px] font-semibold">Xác nhận chi tiết</h2>
          <p className="mt-2 text-[15px]">AI đã soạn từ mô tả và tài liệu của bạn. Bấm vào chữ để sửa.</p>
          {kit.warnings?.length > 0 && <div className="mt-4 space-y-2">{kit.warnings.map((w) => <div key={w} className="flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-[14px] text-amber-900"><AlertTriangle size={16} className="mt-0.5 shrink-0 text-amber-600" />{w}</div>)}</div>}
          <div className="mt-6"><label className="label">Tên khóa học</label><div className="field"><Editable value={kit.title} className="block" placeholder="Tên khóa học" onChange={(v) => up((x) => { x.title = v })} /></div></div>
          <div className="mt-6"><label className="label">Đối tượng học</label><div className="field min-h-[80px]"><Editable value={kit.audience} multiline className="block" placeholder="Ai học, họ đã biết gì" onChange={(v) => up((x) => { x.audience = v })} /></div></div>
          {[['Mục tiêu', 'goals'], ['Điều cần nhớ', 'takeaways'], ['Chỉ số thành công', 'metrics']].map(([l, k]) => (
            <div key={k} className="mt-6">
              <label className="label">{l}</label>
              <div className="field space-y-1"><EditableList items={kit[k]?.length ? kit[k] : ['']} placeholder="Nhập ý, Enter để thêm dòng" itemClass="block" onChange={(v) => up((x) => { x[k] = v })} render={(el) => <div className="flex gap-2"><span className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-neutral-400" /><div className="flex-1">{el}</div></div>} /></div>
            </div>
          ))}
          <div className="mt-6 rounded-2xl border border-violet-200 bg-violet-50/50 p-4">
            <div className="flex items-center gap-2 text-[15px] font-semibold"><Link2 size={16} className="text-violet-600" />Gắn với khung năng lực</div>
            <p className="mt-1 text-[13px] text-neutral-600">Khóa được gắn kỹ năng và mức năng lực người học cần đạt sau khóa. AI soạn nội dung theo mức này. Độ khó từng câu hỏi (dễ, trung bình, khó) chọn riêng khi tạo đề.</p>
            <div className="mt-3 grid grid-cols-2 gap-3">
              <div><div className="mb-1 text-[13px] font-medium">Kỹ năng</div>
                <select className="field py-2" value={kit.skill ?? ''} onChange={(e) => up((x) => { x.skill = e.target.value || null })}><option value="">Chưa chọn</option>{skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></div>
              <div><div className="mb-1 text-[13px] font-medium">Mức năng lực cần đạt</div>
                <select className="field py-2" value={kit.level ?? 1} onChange={(e) => up((x) => { x.level = +e.target.value })}>{LEVELS.map((l) => <option key={l.v} value={l.v}>{l.name}</option>)}</select></div>
            </div>
          </div>
          <div className="mt-6">
            <label className="label">Tài liệu nguồn được phép dùng</label>
            {kit.sources.length === 0 && <p className="text-[14px] text-amber-700">Chưa có tài liệu. AI chỉ dựng khung và đánh dấu chỗ cần bổ sung.</p>}
            {kit.sources.map((s) => <div key={s.id} className="mb-1.5 flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-[14px]"><FileText size={15} className="text-sky-600" /><span className="flex-1">{s.name}</span>{s.sensitive && <span className="chip bg-amber-50 text-amber-700">Có thể chứa dữ liệu nhạy cảm</span>}<span className="text-neutral-500">v{s.version}</span></div>)}
          </div>
          <div className="mt-6">
            <label className="label flex items-center gap-2">Khóa này cần bao nhiêu phần luyện tập? <Info size={15} className="text-neutral-500" /></label>
            <Segmented value={kit.practice} onChange={(v) => up((x) => { x.practice = v })} options={[['less', 'Ít'], ['balanced', 'Cân bằng'], ['more', 'Nhiều']]} />
          </div>
        </section>

        <section className="px-12 py-6">
          <span className="grid h-8 w-8 place-items-center rounded-full bg-sky-600 text-[15px] font-semibold text-white">2</span>
          <h2 className="mt-4 text-[28px] font-semibold">Khóa sẽ được soạn thế nào</h2>
          <p className="mt-2 max-w-[640px] text-[15px]">Khóa gồm các bài học; mỗi bài có các hoạt động học (Learning Item) cùng cấp: Bài đọc, Slide, Video, Tình huống, Thực hành, Quiz. Mỗi item soạn từ tài liệu nguồn và bổ sung cho nhau, bài không bắt buộc có Bài đọc.</p>
          <ol className="mt-8 max-w-[680px] space-y-4">
            {[
              ['Dàn ý bài học', 'AI đề xuất các bài và ý chính từ tài liệu nguồn. Bạn thêm, bớt, sắp lại và chọn dạng item cho từng bài.'],
              ['Item của từng bài', 'AI soạn các item đã chọn, mỗi đoạn ghi nguồn. Bạn sửa và mời chuyên gia review.'],
              ['Kiểm tra', 'Thêm Kiểm tra nhanh hoặc Kiểm tra cuối bài vào từng bài; Đánh giá cuối khóa nằm ở bài cuối.'],
            ].map(([t, d], i) => (
              <li key={t} className="card flex gap-4 p-5"><span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-neutral-100 text-[14px] font-semibold">{i + 1}</span><div><div className="text-[16px] font-semibold">{t}</div><p className="mt-1 text-[14px] text-neutral-600">{d}</p></div></li>
            ))}
          </ol>
          <div className="mt-6 flex max-w-[680px] flex-wrap gap-2">{[...ITEM_FORMATS, 'exam'].map((k) => <span key={k} className="flex items-center gap-2 rounded-lg border border-line px-3 py-1.5 text-[13px]"><FormatIcon type={k} size={22} r={6} />{FORMATS[k].name}</span>)}</div>
        </section>
      </div>
      <BottomBar>
        <button className="btn-dark h-12 px-6 text-[16px]" disabled={busy} onClick={toOutline}>{busy ? <Spinner size={18} w={2} /> : <>Lập dàn ý bài học<ArrowRight size={18} /></>}</button>
      </BottomBar>
    </div>
  )
}

const MAX_LESSONS = 12
const MAX_FORMATS = 4

/** Dạng item AI soạn cho một bài của dàn ý; thứ tự bấm chọn là thứ tự item trong bài */
function FormatChips({ value, onChange }) {
  const toggle = (k) => {
    if (value.includes(k)) { if (value.length > 1) onChange(value.filter((x) => x !== k)) } else if (value.length < MAX_FORMATS) onChange([...value, k])
  }
  return (
    <div className="mt-1.5 flex flex-wrap gap-1.5">{GEN_FORMATS.map((k) => {
      const at = value.indexOf(k)
      return <button key={k} type="button" aria-pressed={at >= 0} onClick={() => toggle(k)} className={`flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[12px] ${at >= 0 ? 'border-ink bg-neutral-50 font-semibold' : 'border-line text-neutral-500 hover:bg-neutral-50'}`}><FormatIcon type={k} size={16} r={4} />{FORMATS[k].name}{at >= 0 && value.length > 1 && <span className="text-neutral-400">{at + 1}</span>}</button>
    })}</div>
  )
}
const copy = (secs) => secs.map((x) => ({ ...x, items: [...x.items] }))

/** Dàn ý các bài học sửa tại chỗ: bấm vào dòng nào sửa dòng đó, Enter thêm ý, lưu ngay */
function OutlineLessons({ sections, onChange }) {
  const set = (fn) => onChange(fn(copy(sections)))
  const move = (i, d) => set((x) => { const [y] = x.splice(i, 1); x.splice(i + d, 0, y); return x })
  return (
    <div className="card divide-y divide-line">
      {sections.map((s, i) => (
        <div key={i} className="group/l flex gap-4 px-5 py-4">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-ink text-[15px] font-semibold text-white">{String(i + 1).padStart(2, '0')}</span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 text-[17px] font-semibold">
              <Editable value={s.t} className="block flex-1" placeholder={`Tên bài ${i + 1}`} onChange={(v) => set((x) => { x[i].t = v; return x })} />
              <span className="flex opacity-0 transition group-hover/l:opacity-100">
                <button disabled={i === 0} onClick={() => move(i, -1)} className="icon-btn h-7 w-7 disabled:opacity-30" title="Lên"><ChevronDown size={15} className="rotate-180" /></button>
                <button disabled={i === sections.length - 1} onClick={() => move(i, 1)} className="icon-btn h-7 w-7 disabled:opacity-30" title="Xuống"><ChevronDown size={15} /></button>
                <button disabled={sections.length === 1} onClick={() => set((x) => x.filter((_, j) => j !== i))} className="icon-btn h-7 w-7 disabled:opacity-30" title="Xóa bài"><Trash2 size={15} /></button>
              </span>
            </div>
            <FormatChips value={s.formats ?? ['text']} onChange={(v) => set((x) => { x[i].formats = v; return x })} />
            <div className="mt-1.5 border-l-2 border-line pl-3"><EditableList items={s.items.length ? s.items : ['']} placeholder="Ý chính" itemClass="block py-0.5 text-[15px]" onChange={(v) => set((x) => { x[i].items = v; return x })} render={(el) => <div className="flex gap-2 text-neutral-700"><span className="mt-2.5 h-1 w-1 shrink-0 rounded-full bg-neutral-400" />{el}</div>} /></div>
          </div>
        </div>
      ))}
      {sections.length < MAX_LESSONS && <button onClick={() => set((x) => [...x, { t: '', items: [''], formats: ['text'] }])} className="flex w-full items-center gap-2 px-5 py-3.5 text-[15px] font-medium text-neutral-600 hover:bg-neutral-50"><Plus size={16} />Thêm bài học</button>}
    </div>
  )
}

export function KitOutline() {
  const { id } = useParams(); const nav = useNavigate()
  const { say } = useStore()
  const qc = useQueryClient()
  const { doc: kit, up, saveState, flush } = useKit(id)
  const skills = useSkills()
  const [det, setDet] = useState(false)
  const [busy, setBusy] = useState(false)
  if (!kit) return <Loading />
  const sections = kit.outline?.sections ?? []
  const named = sections.filter((x) => x.t.trim())
  const gen = async () => {
    setBusy(true)
    try {
      await flush()
      if (!sections.length) { const r = await post(`/kits/${id}/outline`); nav(`/kit/${id}/loading?next=outline`, { state: { jobId: r.jobId } }); return }
      await post(`/kits/${id}/generate`)
      qc.invalidateQueries({ queryKey: ['kits'] }); qc.invalidateQueries({ queryKey: ['kit', id] })
      nav(`/kit/${id}`)
    } catch (e) { say(e.message); setBusy(false) }
  }
  return (
    <div className="min-h-full pb-28">
      <KitHeader kit={kit} step={2} saveText={saveLabel(saveState)} />
      <section className="mx-auto max-w-[820px] px-8 py-7">
        <h2 className="text-[28px] font-semibold">Rà dàn ý bài học</h2>
        <p className="mt-1 text-[15px]">Các bài và ý chính AI đề xuất từ tài liệu nguồn. Sửa cho khớp mục tiêu và chọn dạng item của từng bài; AI soạn từng item từ tài liệu nguồn.</p>
        <div className="card mt-6">
          <button onClick={() => setDet(!det)} className="flex w-full items-center gap-3 px-5 py-3.5 text-[16px]">{det ? <ChevronDown size={18} /> : <ChevronRight size={18} />}Chi tiết đào tạo</button>
          {det && <div className="grid grid-cols-2 gap-4 border-t border-line px-5 py-4 text-[14px]">
            <div><b>Đối tượng</b><p className="mt-1">{kit.audience}</p></div>
            <div><b>Kỹ năng</b><p className="mt-1">{skills.find((s) => s.id === kit.skill)?.name ?? 'Chưa chọn'} · đưa tới mức {kit.level}</p></div>
            <div><b>Mục tiêu</b>{kit.goals.map((g) => <p key={g}>· {g}</p>)}</div>
            <div><b>Chỉ số thành công</b>{kit.metrics.map((g) => <p key={g}>· {g}</p>)}</div>
          </div>}
        </div>
        <div className="mt-8">
          {sections.length
            ? <OutlineLessons sections={sections} onChange={(v) => up((x) => { x.outline = { sections: v } })} />
            : <div className="card p-6 text-[15px] text-neutral-600">Chưa có dàn ý. Bấm <b>Lập dàn ý</b> để AI đề xuất các bài học.</div>}
        </div>
      </section>
      <BottomBar>
        {sections.length > 0 && <span className="mr-auto text-[14px] text-neutral-600">{named.length} bài học</span>}
        <button className="btn-dark h-12 px-6 text-[16px]" disabled={busy || (sections.length > 0 && !named.length)} onClick={gen}>{busy ? <Spinner size={18} w={2} /> : <><Sparkles size={18} className="text-violet-300" />{sections.length ? 'Tạo khóa học' : 'Lập dàn ý'}</>}</button>
      </BottomBar>
    </div>
  )
}
