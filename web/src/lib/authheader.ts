/**
 * Qo'lda yozilgan `Authorization` header'ini tanish va Auth tabiga ko'chirish.
 * Basic token — base64("login:parol"); Bearer — tayyor token. Boshqa sxemalar (Digest, AWS…) tanilmaydi.
 */
import type { KV } from './draft'

export type ParsedAuth = { type: 'basic'; user: string; pass: string } | { type: 'bearer'; token: string }

/** base64 (UTF-8) → matn. Noto'g'ri bo'lsa null. */
export function b64decode(s: string): string | null {
  const t = s.trim().replace(/-/g, '+').replace(/_/g, '/').replace(/\s+/g, '')
  if (!t || !/^[A-Za-z0-9+/]+=*$/.test(t)) return null
  try {
    const bin = atob(t.padEnd(t.length + ((4 - (t.length % 4)) % 4), '='))
    return new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(bin, c => c.charCodeAt(0)))
  } catch { return null }
}

/** "Basic xxx" yoki faqat "xxx" → login/parol. ":" bo'lmasa yoki decode bo'lmasa null. */
export function decodeBasic(value: string): { user: string; pass: string } | null {
  const raw = value.trim().replace(/^basic\s+/i, '')
  if (!raw || raw.includes('{{')) return null
  const txt = b64decode(raw)
  if (txt == null) return null
  const i = txt.indexOf(':')
  if (i < 0) return null
  return { user: txt.slice(0, i), pass: txt.slice(i + 1) }
}

/** Header qiymati → Auth turi. `Bearer {{token}}` ham tanilaveradi (o'zgaruvchi saqlanadi). */
export function parseAuthValue(value: string): ParsedAuth | null {
  const v = (value ?? '').trim()
  const m = /^bearer\s+(.+)$/i.exec(v)
  if (m) return { type: 'bearer', token: m[1].trim() }
  if (/^basic\s+/i.test(v)) {
    const b = decodeBasic(v)
    return b ? { type: 'basic', ...b } : null
  }
  return null
}

/** Yoqilgan, qiymati bor birinchi `Authorization` qatori (katta-kichik harf farqsiz). */
export function authHeaderRow(rows: KV[]): KV | undefined {
  return rows.find(r => r.enabled && r.key.trim().toLowerCase() === 'authorization' && r.value.trim() !== '')
}

export const schemeOf = (value: string) => (/^\s*(\w+)/.exec(value)?.[1] ?? '').replace(/^./, c => c.toUpperCase())
