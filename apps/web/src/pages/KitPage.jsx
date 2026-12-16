import { useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Target, TrendingUp, FileWarning, ArrowRight, Link2, Trash2, PackageOpen, Palette, MessageSquare, Rocket, ShieldCheck } from 'lucide-react'
import { useStore } from '../store'
import { Spinner, Modal, Tip } from '../ui'
import { KitHeader, AddArtifact, useKit, useSkills } from './KitFlow'
import { PublishModal } from './Common'
import { KitExportModal, ExamCreateModal } from './KitShare'
import NotificationBell from '../Notifications'
import { ReviewBadge } from './Review'
import { KitThemeModal } from './KitTheme'
import { LessonTree, ItemSettings } from './LessonTree'
import { Releases } from './Releases'
import { KitQaModal } from './KitQa'
import { Editable, EditableList } from '../edit'
import { saveLabel } from '../hooks'
import { get, post, patch, del } from '../api'

const mmss = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const POLL_MS = 2000
const swap = (list, i, j) => list.map((x, k) => (k === i ? list[j] : k === j ? list[i] : x))

export default function KitPage() {
  const { id } = useParams(); const nav = useNavigate()
  const { say, confirmBox } = useStore()
  const qc = useQueryClient()
  const { doc: kit, up, saveState, reload } = useKit(id)
  const skills = useSkills()
  // cây bài học, theo dõi item đang được AI soạn
  const live = useQuery({
    queryKey: ['kit-live', id], queryFn: () => get(`/kits/${id}`).then((k) => ({ lessons: k.lessons, minutes: k.minutes })),
    refetchInterval: (q) => ((q.state.data?.lessons ?? []).some((l) => l.items.some((a) => a.status === 'generating')) ? POLL_MS : false),
  })
  const changes = useQuery({ queryKey: ['source-changes', id], queryFn: () => get(`/kits/${id}/source-changes`) })
  const [share, setShare] = useState(null)
  const [addTo, setAddTo] = useState(null)
  const [src, setSrc] = useState(false)
  const [exporting, setExporting] = useState(false)
  const review = useQuery({ queryKey: ['kits'], queryFn: () => get('/kits') }).data?.find((k) => k.id === id)?.review
  const [exam, setExam] = useState(null)
  const [settings, setSettings] = useState(null)
  const [theme, setTheme] = useState(false)
  const [qa, setQa] = useState(false)
  if (!kit) return <div className="grid h-full place-items-center"><Spinner /></div>
  // đề trong Kho đề tạo từ tài liệu: không phải khóa học, về Kho đề
  if (kit.bank) return <Navigate to="/library?tab=exams" replace />
  const lessons = live.data?.lessons ?? kit.lessons
  const minutes = live.data?.minutes ?? kit.minutes
  const itemCount = lessons.reduce((n, l) => n + l.items.length, 0)
  const lessonCount = lessons.filter((l) => l.kind !== 'assessment').length
  const skill = skills.find((s) => s.id === kit.skill)
  const run = async (fn, ok) => { try { await fn(); await live.refetch(); if (ok) say(ok) } catch (e) { say(e.message) } }
  const normal = lessons.filter((l) => l.kind !== 'assessment')
  const actions = {
    rename: (l, title) => { if (title.trim()) run(() => patch(`/lessons/${l.id}`, { title: title.trim() })) },
    addLesson: () => run(() => post(`/kits/${id}/lessons`, { title: `Bài ${normal.length + 1}` }), 'Đã thêm bài học'),
    moveLesson: (l, d) => {
      const i = normal.findIndex((x) => x.id === l.id)
      if (i + d < 0 || i + d >= normal.length) return
      run(() => post(`/kits/${id}/lessons/order`, { ids: swap(normal, i, i + d).map((x) => x.id) }))
    },
    removeLesson: async (l) => {
      if (!(await confirmBox(`Xóa bài "${l.title}" và ${l.items.length} hoạt động trong bài? Thao tác này không hoàn tác được.`, { ok: 'Xóa', danger: true }))) return
      run(() => del(`/lessons/${l.id}`), 'Đã xóa bài học')
    },
    orderItems: (l, ids) => run(() => post(`/lessons/${l.id}/items/order`, { ids })),
    addItem: (l) => setAddTo(l),
    publish: (a) => setShare(a),
    regen: (a) => run(() => post(`/artifacts/${a.id}/regenerate`), 'AI đang soạn lại'),
    removeItem: async (a) => {
      if (!(await confirmBox(`Xóa "${a.title}"? Thao tác này không hoàn tác được.`, { ok: 'Xóa', danger: true }))) return
      run(() => del(`/artifacts/${a.id}`), 'Đã xóa hoạt động'); qc.invalidateQueries({ queryKey: ['kits'] })
    },
    createExam: (l) => setExam({ lesson: l }),
    settings: (a, l) => setSettings({ item: a, lesson: l }),
    setObjectives: (l, objectives) => run(() => patch(`/lessons/${l.id}`, { objectives })),
  }
  const addItem = async (item) => {
    const l = addTo; setAddTo(null)
    run(() => post(`/lessons/${l.id}/items`, { type: item.type, title: item.title, summary: item.summary ?? '', ai: item.ai }), item.ai ? 'AI đang soạn hoạt động mới' : 'Đã thêm item trống')
  }
  const saveSettings = (values) => {
    const a = settings.item; setSettings(null)
    run(() => patch(`/artifacts/${a.id}`, values), 'Đã lưu thiết lập item')
  }
  const release = async () => {
    if (!(await confirmBox('Phát hành khóa: xuất bản mọi hoạt động đã sẵn sàng và ghim phiên bản của cả khóa. Tiếp tục?', { ok: 'Phát hành' }))) return
    try {
      const r = await post(`/kits/${id}/releases`, { note: '' })
      await live.refetch(); reload(); qc.invalidateQueries({ queryKey: ['releases', id] })
      say(r.created ? `Đã phát hành khóa phiên bản ${r.release.version}` : `Không có thay đổi so với phiên bản ${r.release.version}`)
    } catch (e) { say(e.message) }
  }
  const delKit = async () => {
    if (!(await confirmBox(`Xóa cả khóa "${kit.title}" và ${itemCount} hoạt động? Thao tác này không hoàn tác được.`, { ok: 'Xóa', danger: true }))) return
    await del(`/kits/${id}`); qc.invalidateQueries({ queryKey: ['kits'] }); nav('/library')
  }
  const ch = changes.data ?? []

  return (
    <div className="min-h-full pb-24">
      <KitHeader kit={kit} saveText={saveLabel(saveState)} />
      <div className="fixed right-5 top-2.5 z-40 flex items-center gap-1">
        <button onClick={() => setQa(true)} className="btn-line btn-sm mr-1 h-9"><ShieldCheck size={15} />QA</button>
        <button onClick={() => setTheme(true)} className="btn-line btn-sm mr-1 h-9"><Palette size={15} />Giao diện</button>
        <button onClick={() => nav(`/review/${id}`)} className="btn-line btn-sm mr-1 h-9"><MessageSquare size={15} />Review{review?.open > 0 && <span className="ml-0.5 rounded-full bg-brand px-1.5 text-[11px] font-semibold text-white">{review.open}</span>}</button>
        <button onClick={() => setExporting(true)} className="btn-dark btn-sm mr-1 h-9"><PackageOpen size={15} />Xuất khóa học</button>
        <Tip label="Xóa khóa học" onClick={delKit}><Trash2 size={19} /></Tip>
        <span className="mx-1 h-6 w-px bg-line" aria-hidden />
        <NotificationBell />
      </div>
      <div className="mx-auto max-w-[880px] px-6 pt-10">
        <button onClick={() => nav(`/review/${id}`)} className="mb-5 flex w-full items-center gap-3 rounded-xl border border-line px-4 py-3 text-left text-[14px] hover:bg-neutral-50">
          <MessageSquare size={18} className="shrink-0 text-neutral-500" /><span className="flex-1">Review: <ReviewBadge review={review} />{review?.open > 0 && <span className="ml-2 text-neutral-600">· {review.open} góp ý chưa xử lý</span>}</span><ArrowRight size={16} className="text-neutral-400" />
        </button>
        <h1 className="text-[26px] font-semibold"><Editable value={kit.title} className="block" placeholder="Tên khóa học" onChange={(v) => up((k) => { k.title = v })} /></h1>
        <p className="mt-3 text-[16px] leading-relaxed"><Editable value={kit.desc} multiline className="block" placeholder="Mô tả khóa học" onChange={(v) => up((k) => { k.desc = v })} /></p>
        <div className="mt-3 flex flex-wrap gap-2 text-[13px]">
          {skill && <span className="chip bg-violet-50 text-violet-700"><Link2 size={12} />{skill.name} · đưa tới mức {kit.level}</span>}
          {kit.sources.map((s) => <span key={s.id} className="chip">{s.name} · v{s.version}</span>)}
        </div>

        {ch.length > 0 && (
          <div className="mt-6 flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4">
            <FileWarning size={20} className="mt-0.5 text-amber-600" />
            <div className="flex-1 text-[15px]"><b>Tài liệu nguồn đã có bản mới.</b> {ch.map((c) => `${c.sourceName} v${c.from} → v${c.to}`).join(', ')}. AI tìm thấy {ch.reduce((n, c) => n + c.parts.length, 0)} phần đang trích đoạn bị đổi. Gói xuất vẫn dùng bản cũ cho tới khi bạn xuất bản bản cập nhật.</div>
            <button className="btn-dark btn-sm" onClick={() => setSrc(true)}>Xem phần bị ảnh hưởng</button>
          </div>
        )}

        <div className="mt-6 grid grid-cols-2 gap-8 rounded-2xl border border-dashed border-line px-5 py-5">
          {[[Target, 'Mục tiêu', 'goals'], [TrendingUp, 'Chỉ số thành công', 'metrics']].map(([I, t, k]) => (
            <div key={t}><div className="flex items-center gap-2 text-[16px] font-semibold"><I size={18} className="text-sky-600" />{t}</div>
              <ul className="mt-3 space-y-1.5"><EditableList items={kit[k]?.length ? kit[k] : ['']} itemClass="block flex-1" onChange={(v) => up((x) => { x[k] = v })} render={(el) => <li className="flex gap-2 text-[14px]"><span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-ink" />{el}</li>} /></ul></div>
          ))}
        </div>

        <div className="mt-10 flex items-end gap-3">
          <div className="flex-1"><h2 className="text-[19px] font-semibold">Nội dung khóa học</h2><p className="mt-0.5 text-[14px] text-neutral-600">{lessonCount} bài học · {itemCount} hoạt động · {minutes} phút</p></div>
          <button className="btn-dark btn-sm h-9" onClick={release}><Rocket size={15} />Phát hành khóa</button>
        </div>
        <LessonTree lessons={lessons} actions={actions} />
        <Releases kitId={id} />
      </div>

      <PublishModal open={!!share} art={share} onClose={() => setShare(null)} onChanged={() => { live.refetch(); reload(); qc.invalidateQueries({ queryKey: ['kits'] }) }} />
      <KitQaModal open={qa} kitId={id} onClose={() => setQa(false)} onOpenItem={(aid) => nav(`/edit/${aid}`)} />
      <KitThemeModal open={theme} kit={kit} onClose={() => setTheme(false)} onSave={(v) => { up((k) => { k.theme = v.theme; k.img = v.img }); say('Đã lưu giao diện khóa') }} />
      <KitExportModal open={exporting} kit={kit} onClose={() => setExporting(false)} onChanged={() => { live.refetch(); reload() }} />
      <ExamCreateModal open={!!exam} kit={kit} lesson={exam?.lesson ?? null} onClose={() => setExam(null)} onCreated={() => live.refetch()} />
      {settings && <ItemSettings item={settings.item} lesson={settings.lesson} onClose={() => setSettings(null)} onSave={saveSettings} />}
      <AddArtifact kitId={id} open={!!addTo} initial="deck" onClose={() => setAddTo(null)} onAdd={addItem} />
      <Modal open={src} onClose={() => setSrc(false)} title="Phần bị ảnh hưởng khi tài liệu nguồn đổi" w={680} footer={<button className="btn-dark h-10" onClick={() => setSrc(false)}>Đóng</button>}>
        {ch.map((c) => (
          <div key={c.sourceId} className="mb-4">
            <div className="text-[14px] font-semibold text-neutral-600">{c.sourceName}: v{c.from} → v{c.to}</div>
            {c.parts.map((p, i) => (
              <button key={i} onClick={() => nav(`/edit/${p.artifactId}${p.blockId ? `?b=${p.blockId}` : ''}`)} className="flex w-full items-start gap-3 border-b border-line py-3 text-left last:border-0 hover:bg-neutral-50">
                <ArrowRight size={16} className="mt-1 shrink-0 text-amber-600" />
                <div className="flex-1"><div className="text-[15px] font-semibold">{p.where}</div><div className="text-[14px] text-neutral-600">{p.what}</div></div>
                {p.t != null && <span className="text-[13px] text-neutral-500">{mmss(p.t)}</span>}
              </button>
            ))}
          </div>
        ))}
      </Modal>
    </div>
  )
}
