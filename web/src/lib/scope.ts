/** O'zgaruvchi scope'lari (Postman tartibi, past → yuqori): Global < Collection < Papka(lar) < Environment [< Data < Local — bajarilish paytida]. */
import { authHeaderRow } from './authheader'
import { useTree } from '../stores/tree'
import { useWorkspace } from '../stores/workspace'
import { isFolder, type Collection, type FolderItem, type TreeItem } from '../types/model'
import { resolveAuth, authHeader, type AuthDraft, type PmAuth } from './auth'
import { specFromDraft, type RequestDraft } from './draft'
import { ensureToken, tokenFor } from './oauth'
import { mergeSettings } from './settings'
import { isSealed } from './secrets'

export interface VarInfo { value: string; scope: string; secret: boolean }
export type VarMap = Record<string, VarInfo>

type Raw = { key?: string; value?: any; current?: any; disabled?: boolean; enabled?: boolean; type?: string }
export function layer(out: VarMap, rows: Raw[] | undefined, scope: string) {
  for (const v of rows ?? []) {
    if (!v?.key || v.disabled || v.enabled === false) continue
    const val = v.current != null ? v.current : v.value        // muhit/globals: Joriy qiymat Boshlang'ichdan ustun
    if (isSealed(val)) continue                                // Keychain ochilmagan: shifrlangan matn serverga yuborilmaydi
    out[v.key] = { value: val == null ? '' : String(val), scope, secret: v.type === 'secret' }
  }
}

/** Collection'dan elementgacha papkalar (tashqaridan ichkariga). */
export function folderPath(col: Collection | undefined, id: string | null): FolderItem[] {
  if (!col || !id) return []
  const walk = (xs: TreeItem[], trail: FolderItem[]): FolderItem[] | null => {
    for (const x of xs) {
      if (x.id === id) return trail
      if (isFolder(x)) { const r = walk(x.item, [...trail, x]); if (r) return r }
    }
    return null
  }
  return walk(col.item, []) ?? []
}

/** `ref` = "collectionId:itemId" | "collectionId" | null (saqlanmagan so'rov). */
export function scopedVars(ref: string | null): VarMap {
  const tree = useTree(), ws = useWorkspace()
  const out: VarMap = {}
  layer(out, ws.globals as Raw[], 'Globals')
  const [cid, id] = (ref ?? '').split(':')
  const col = cid ? tree.cols[cid] : undefined
  if (col) {
    layer(out, col.variable as Raw[], 'Collection')
    for (const f of folderPath(col, id || null)) layer(out, (f as any).variable, 'Folder: ' + f.name)
  }
  layer(out, ws.activeEnv?.values as Raw[], 'Environment')
  return out
}
export const flatVars = (ref: string | null): Record<string, string> =>
  Object.fromEntries(Object.entries(scopedVars(ref)).map(([k, v]) => [k, v.value]))

/** Elementning (yoki papkaning) auth meros zanjiri: ichkaridan tashqariga, oxirida collection. `self` — papka bo'lsa uning o'zi ham kiradi. */
export function authChain(ref: string | null, includeSelfFolder = false): PmAuth[] {
  const [cid, id] = (ref ?? '').split(':')
  const col = cid ? useTree().cols[cid] : undefined
  if (!col) return []
  const path = folderPath(col, id || null)
  if (includeSelfFolder && id) { const self = useTree().findItem(cid, id); if (self && isFolder(self)) path.push(self) }
  return [...path.reverse().map(f => (f as any).auth as PmAuth), col.auth as PmAuth]
}

/** "Meros" qaysi tugundan kelayotgani: eng yaqin ota-papka / collection. `null` — hech birida auth yo'q. */
export interface AuthSource { scope: 'collection' | 'folder'; name: string; id: string; cid: string; type: string; pm: any }
export function authSource(ref: string | null): AuthSource | null {
  const tree = useTree()
  const [cid, id] = (ref ?? '').split(':')
  const col = cid ? tree.cols[cid] : undefined
  if (!col) return null
  for (const f of folderPath(col, id || null).reverse()) {
    const a = (f as any).auth
    if (a && a.type) return { scope: 'folder', name: f.name, id: f.id, cid, type: a.type, pm: a }
  }
  const a = col.auth as any
  return a && a.type ? { scope: 'collection', name: col.info.name, id: '', cid, type: a.type, pm: a } : null
}

export const effectiveAuth = (a: AuthDraft, ref: string | null) => resolveAuth(a, authChain(ref))

/** Yuborishdan oldin async tayyorgarlik: OAuth token (olish/yangilash). Xato bo'lsa Error tashlaydi. */
export async function prepareAuth(d: RequestDraft, ref: string | null, extraVars: Record<string, string> = {}) {
  if (authHeaderRow(d.headers)) return
  const a = effectiveAuth(d.auth, ref)
  if (a.type === 'oauth2') await ensureToken(a, { ...flatVars(ref), ...extraVars })
}

/** Qoralama + meros auth + scope'li o'zgaruvchilar → engine spec. */
export function specFor(d: RequestDraft, ref: string | null, extraVars: Record<string, string> = {}) {
  const spec = specFromDraft(d, { ...flatVars(ref), ...extraVars })
  Object.assign(spec, mergeSettings(useWorkspace().settings, d.settings))
  // Qo'lda yozilgan Authorization header'i ustun (Postman kabi): Auth tabi bu holda yuborilmaydi, ikki marta ketmaydi
  if (authHeaderRow(d.headers)) { spec.authorization = ''; return spec }
  const a = effectiveAuth(d.auth, ref)
  spec.authorization = authHeader(a)
  if (a.type === 'apikey' || a.type === 'digest' || a.type === 'awsv4' || a.type === 'jwt' || a.type === 'hawk' || a.type === 'ntlm') spec.auth_config = { type: a.type, ...a.cfg }
  else if (a.type === 'oauth2') {
    const t = tokenFor(a)
    if (t) {
      if (a.cfg.addTokenTo === 'queryParams') spec.params.push({ name: 'access_token', value: t.access_token })
      else spec.authorization = `${a.cfg.headerPrefix ?? 'Bearer'} ${t.access_token}`.trim()
    }
  }
  return spec
}
