/** So'rov sozlamalari: global (workspace) + so'rov darajasidagi qayta belgilash. Faqat berilgan kalitlar yuboriladi. */
export interface ReqSettings {
  follow_redirects?: boolean; max_redirects?: number; http2?: boolean; ssl_verify?: boolean
  proxy?: string; cert?: string; cert_key?: string; ca_bundle?: string; use_cookies?: boolean
  /** soniya; 0 — cheklanmagan; berilmagan — DEFAULT_TIMEOUT */
  timeout?: number
}
export const SETTING_KEYS: (keyof ReqSettings)[] = ['follow_redirects', 'max_redirects', 'http2', 'ssl_verify', 'proxy', 'cert', 'cert_key', 'ca_bundle', 'use_cookies', 'timeout']
export const DEFAULT_TIMEOUT = 30

const present = (v: unknown) => v !== undefined && v !== null && v !== '' && !(typeof v === 'number' && Number.isNaN(v))
export function cleanSettings(s: ReqSettings | undefined | null): ReqSettings {
  const out: Record<string, unknown> = {}
  for (const k of SETTING_KEYS) if (present((s as any)?.[k])) out[k] = (s as any)[k]
  return out as ReqSettings
}
/** So'rov sozlamalari globalni bosadi. */
export const mergeSettings = (global: ReqSettings | undefined, own: ReqSettings | undefined): ReqSettings => ({ ...cleanSettings(global), ...cleanSettings(own) })

/** Host/metod xavfsizligi (workspace meta.safety). */
export interface Safety { test_hosts: string[]; prod_hosts: string[]; skip_hosts: string[]; single_confirm: boolean; dev_runner_writes: boolean }
export const DEFAULT_SAFETY: Safety = { test_hosts: [], prod_hosts: [], skip_hosts: [], single_confirm: false, dev_runner_writes: false }
/** «Meros'ga o'tkazish» taklifi: ko'rinishi (toast — sukut) va papka bo'yicha «so'ramaslik» / rad etilgan so'rovlar. */
export interface AuthOffers { mode: 'toast' | 'dialog'; nodes: Record<string, { off: boolean; kept: string[] }> }
export const DEFAULT_AUTH_OFFERS: AuthOffers = { mode: 'toast', nodes: {} }
