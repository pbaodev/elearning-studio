// Thư viện → Brand kit & Theme: nhận diện công ty (màu nhấn, bộ font, logo, chữ chân slide) và theme công ty tự tạo.
// Bộ slide chỉ ghi khóa theme / brand kit, nên sửa ở đây thì mọi bộ slide đang dùng đổi theo.
import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ImagePlus, Plus, Star, Trash2 } from 'lucide-react'
import { useStore } from '../store'
import { Modal, Spinner } from '../ui'
import { ImagePicker } from '../ImagePicker'
import { ACCENTS, FONTS } from '../theme'
import { IMG } from '../data'
import { get, post, put, del } from '../api'
import { DeckThumb } from './Slides'

const SAMPLE = { id: 'sample', layout: 'bullets', kicker: 'Xem trước', title: 'Tiêu đề slide', items: ['Ý chính thứ nhất', 'Ý chính thứ hai'], notes: '' }
const EMPTY_KIT = { name: '', accent: ACCENTS[0][0], font: 'classic', logo: null, footer: '', isDefault: false }
const EMPTY_THEME = { name: '', accent: ACCENTS[3][0], font: 'modern', bg: '#ffffff' }

const ColorRow = ({ value, onChange }) => (
  <div className="flex flex-wrap items-center gap-2">{ACCENTS.map(([c, n]) => <button key={c} type="button" title={n} onClick={() => onChange(c)} className={`h-7 w-7 rounded-full border-2 ${value === c ? 'border-ink' : 'border-transparent'}`} style={{ background: c }} />)}
    <input type="color" value={value} onChange={(e) => onChange(e.target.value)} className="h-7 w-10 cursor-pointer rounded border border-line" aria-label="Màu tùy chọn" /></div>
)
const FontRow = ({ value, onChange }) => (
  <div className="grid grid-cols-3 gap-2">{Object.entries(FONTS).map(([k, f]) => <button key={k} type="button" onClick={() => onChange(k)} className={`rounded-xl border px-3 py-2 text-left ${value === k ? 'border-ink bg-neutral-50' : 'border-line'}`}><div className="font-semibold">{f.name}</div><div className="text-[12px] text-neutral-500">{f.desc}</div></button>)}</div>
)

export function BrandKits() {
  const { say } = useStore()
  const qc = useQueryClient()
  const kits = useQuery({ queryKey: ['brand-kits'], queryFn: () => get('/brand-kits') })
  const themes = useQuery({ queryKey: ['slide-themes'], queryFn: () => get('/slide-themes') })
  const [kit, setKit] = useState(null) // đang sửa / tạo
  const [theme, setTheme] = useState(null)
  const refresh = () => ['brand-kits', 'slide-themes', 'presentations', 'presentation'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
  const removeKit = async (b) => { if (!confirm(`Xóa brand kit "${b.name}"? Bộ slide đang dùng sẽ quay về màu, font của theme.`)) return; try { await del(`/brand-kits/${b.id}`); refresh() } catch (e) { say(e.message) } }
  const removeTheme = async (t) => { if (!confirm(`Xóa theme "${t.name}"? Bộ slide đang dùng chuyển về theme Cổ điển.`)) return; try { const r = await del(`/slide-themes/${t.id}`); say(r.moved ? `Đã chuyển ${r.moved} bộ slide về theme Cổ điển` : 'Đã xóa theme'); refresh() } catch (e) { say(e.message) } }
  return (
    <div className="mt-5 space-y-8">
      <section>
        <div className="flex items-center"><div className="flex-1"><div className="text-[18px] font-semibold">Brand kit</div><p className="text-[14px] text-neutral-600">Màu nhấn, bộ font, logo và chữ chân slide của công ty. Bộ mặc định tự áp cho bộ slide mới.</p></div>
          <button className="btn-dark h-10" onClick={() => setKit(EMPTY_KIT)}><Plus size={16} />Tạo brand kit</button></div>
        {kits.isLoading && <div className="mt-4"><Spinner /></div>}
        <div className="mt-4 grid grid-cols-3 gap-5">{(kits.data ?? []).map((b) => (
          <div key={b.id} className="card overflow-hidden">
            <DeckThumb s={SAMPLE} theme={{ accent: b.accent, font: b.font, bg: '#ffffff', footer: b.footer, logo: b.logo }} />
            <div className="flex items-center gap-2 p-4"><div className="min-w-0 flex-1"><div className="truncate font-semibold">{b.name}</div><div className="text-[13px] text-neutral-500">{b.isDefault ? <span className="inline-flex items-center gap-1"><Star size={12} />Mặc định</span> : FONTS[b.font]?.name}</div></div>
              <button className="btn-line h-9" onClick={() => setKit(b)}>Sửa</button><button className="grid h-9 w-9 place-items-center rounded-full hover:bg-neutral-100" onClick={() => removeKit(b)} aria-label="Xóa"><Trash2 size={15} /></button></div>
          </div>))}</div>
      </section>
      <section>
        <div className="flex items-center"><div className="flex-1"><div className="text-[18px] font-semibold">Theme</div><p className="text-[14px] text-neutral-600">Theme dựng sẵn và theme riêng của công ty (màu nhấn, bộ font, màu nền slide).</p></div>
          <button className="btn-line h-10" onClick={() => setTheme(EMPTY_THEME)}><Plus size={16} />Tạo theme</button></div>
        <div className="mt-4 grid grid-cols-4 gap-4">{(themes.data ?? []).map((t) => (
          <div key={t.id} className="card overflow-hidden"><DeckThumb s={SAMPLE} theme={{ ...t.tokens, footer: '', logo: null }} />
            <div className="flex items-center gap-2 px-3 py-2.5"><div className="flex-1 font-medium">{t.name}{t.builtin && <span className="ml-1.5 text-[12px] font-normal text-neutral-500">dựng sẵn</span>}</div>
              {!t.builtin && <button className="grid h-8 w-8 place-items-center rounded-full hover:bg-neutral-100" onClick={() => removeTheme(t)} aria-label="Xóa theme"><Trash2 size={14} /></button>}</div></div>))}</div>
      </section>
      {kit && <KitModal value={kit} onClose={() => setKit(null)} onSaved={() => { setKit(null); refresh() }} />}
      {theme && <ThemeModal value={theme} onClose={() => setTheme(null)} onSaved={() => { setTheme(null); refresh() }} />}
    </div>
  )
}

function KitModal({ value, onClose, onSaved }) {
  const { say } = useStore()
  const [o, setO] = useState(value)
  const [pick, setPick] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setO((x) => ({ ...x, [k]: v }))
  const save = async () => {
    setBusy(true)
    const body = { name: o.name, accent: o.accent, font: o.font, logo: o.logo || null, footer: o.footer, isDefault: o.isDefault || undefined }
    try { await (o.id ? put(`/brand-kits/${o.id}`, body) : post('/brand-kits', body)); say('Đã lưu brand kit'); onSaved() } catch (e) { say(e.message) } finally { setBusy(false) }
  }
  return (
    <Modal open onClose={onClose} w={640} title={o.id ? 'Sửa brand kit' : 'Tạo brand kit'} footer={<button className="btn-dark h-10" disabled={busy || !o.name.trim()} onClick={save}>{busy ? <Spinner size={18} w={2} /> : 'Lưu'}</button>}>
      <div className="grid grid-cols-[1fr_220px] gap-5 text-[14px]">
        <div className="space-y-4">
          <label className="block"><div className="mb-1 font-medium">Tên</div><input className="field py-2" value={o.name} onChange={(e) => set('name', e.target.value)} placeholder="Ví dụ: Nhận diện 2026" /></label>
          <div><div className="mb-1 font-medium">Màu nhấn</div><ColorRow value={o.accent} onChange={(v) => set('accent', v)} /></div>
          <div><div className="mb-1 font-medium">Bộ font</div><FontRow value={o.font} onChange={(v) => set('font', v)} /></div>
          <label className="block"><div className="mb-1 font-medium">Chữ chân slide</div><input className="field py-2" maxLength={80} value={o.footer} onChange={(e) => set('footer', e.target.value)} placeholder="Ví dụ: Công ty demo · Tài liệu nội bộ" /></label>
          <div><div className="mb-1 font-medium">Logo</div><div className="flex items-center gap-2">
            {o.logo && <img src={IMG[o.logo]?.src ?? o.logo} alt="" className="h-10 max-w-[140px] rounded border border-line object-contain" />}
            <button type="button" className="btn-line h-9" onClick={() => setPick(true)}><ImagePlus size={15} />{o.logo ? 'Đổi logo' : 'Chọn logo'}</button>
            {o.logo && <button type="button" className="text-[13px] text-neutral-500" onClick={() => set('logo', null)}>Bỏ logo</button>}</div></div>
          <label className="flex items-center gap-2"><input type="checkbox" checked={!!o.isDefault} disabled={value.isDefault} onChange={(e) => set('isDefault', e.target.checked)} />Đặt làm brand kit mặc định</label>
        </div>
        <div><div className="mb-1 font-medium">Xem trước</div><DeckThumb s={SAMPLE} theme={{ accent: o.accent, font: o.font, bg: '#ffffff', footer: o.footer, logo: o.logo }} className="rounded-lg border border-line" /></div>
      </div>
      <ImagePicker open={pick} onClose={() => setPick(false)} value={o.logo} title="Chọn logo" onPick={(v) => set('logo', v)} />
    </Modal>
  )
}

function ThemeModal({ value, onClose, onSaved }) {
  const { say } = useStore()
  const [o, setO] = useState(value)
  const [busy, setBusy] = useState(false)
  const set = (k, v) => setO((x) => ({ ...x, [k]: v }))
  const save = async () => { setBusy(true); try { await post('/slide-themes', o); say('Đã tạo theme'); onSaved() } catch (e) { say(e.message) } finally { setBusy(false) } }
  return (
    <Modal open onClose={onClose} w={640} title="Tạo theme" footer={<button className="btn-dark h-10" disabled={busy || !o.name.trim()} onClick={save}>{busy ? <Spinner size={18} w={2} /> : 'Tạo theme'}</button>}>
      <div className="grid grid-cols-[1fr_220px] gap-5 text-[14px]">
        <div className="space-y-4">
          <label className="block"><div className="mb-1 font-medium">Tên</div><input className="field py-2" value={o.name} onChange={(e) => set('name', e.target.value)} /></label>
          <div><div className="mb-1 font-medium">Màu nhấn</div><ColorRow value={o.accent} onChange={(v) => set('accent', v)} /></div>
          <div><div className="mb-1 font-medium">Bộ font</div><FontRow value={o.font} onChange={(v) => set('font', v)} /></div>
          <label className="flex items-center gap-2"><span className="font-medium">Màu nền slide</span><input type="color" value={o.bg} onChange={(e) => set('bg', e.target.value)} className="h-7 w-10 cursor-pointer rounded border border-line" /><span className="text-neutral-500">nên chọn màu sáng để chữ dễ đọc</span></label>
        </div>
        <div><div className="mb-1 font-medium">Xem trước</div><DeckThumb s={SAMPLE} theme={{ ...o, footer: '', logo: null }} className="rounded-lg border border-line" /></div>
      </div>
    </Modal>
  )
}
