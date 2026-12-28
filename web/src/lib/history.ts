import { useTabs } from '../stores/tabs'
import { useTree } from '../stores/tree'
import { draftFromItem, type KV, type RequestDraft } from './draft'
import { effectiveAuth } from './scope'
import { showToast } from './ui'
import type { RequestItem } from '../types/model'

/** Tarixda token va parollar o'rniga yoziladigan belgi (`apirunner/storage/redact.py` MASK bilan bir xil). */
export const MASK = '******'
const masked = (v: unknown) => typeof v === 'string' && v.includes(MASK)

/** Yashirilgan qiymatlarni saqlangan so'rovdan tiklaydi; topilmasa bo'sh qoldiradi. Qaytaradi: nechtasi bo'sh qoldi. */
export function restoreMasked(d: RequestDraft, saved: RequestDraft | null): number {
  let lost = 0
  const fix = (rows: KV[], from: KV[] | undefined) => {
    for (const r of rows) {
      if (!masked(r.value)) continue
      r.value = from?.find(x => x.enabled && x.key.trim().toLowerCase() === r.key.trim().toLowerCase())?.value ?? ''
      if (!r.value) lost++
    }
  }
  fix(d.headers, saved?.headers)
  fix(d.params, saved?.params)
  return lost
}

/** Tarix yozuvidan yangi tab ochadi (Sidebar va History drawer uchun yagona). */
export function openFromHistory(h: { payload: any }) {
  const tabs = useTabs()
  const t = tabs.openNew()
  const p = h.payload
  const auth: string = masked(p.authorization) ? '' : p.authorization
  const url: string = typeof p.url === 'string' ? p.url.split(MASK).join('') : p.url
  const d = draftFromItem({ id: 'h', name: 'Tarixdan', request: { method: 'GET', header: [], url: { raw: '' } }, response: [], 'x-apirunner': { legacy: { ...p, url, authorization: auth, method: p.protocol ? 'GET' : p.method, headers: p.headers ?? [], params: p.params ?? [] }, ...(p.protocol ? { protocol: p.protocol, proto: p.proto } : {}) } } as RequestItem)
  if (p.redacted) {
    const [cid, id] = String(p.source_ref ?? '').split(':')
    const item = cid && id ? useTree().findItem(cid, id) as RequestItem | undefined : undefined
    const saved = item?.request ? draftFromItem(item) : null
    const savedAuth = saved ? effectiveAuth(saved.auth, p.source_ref) : null
    let lost = restoreMasked(d, saved)
    if (masked(p.authorization) || Object.values(p.auth_config ?? {}).some(masked)) {
      if (savedAuth && savedAuth.type !== 'none') d.auth = JSON.parse(JSON.stringify(savedAuth))
      else lost++
    }
    if (url !== p.url) lost++
    if (lost) showToast('Token va parollar tarixda saqlanmaydi — ularni qayta kiriting', 'warn')
  }
  t.draft = d
  t.title = 'Tarixdan'
  tabs.touch(t.id)
}
