/** AI yordamchi, MCP va Telegram sozlamalari (server: `workspace/integrations.json`). Kalit va tokenlar serverdan qaytmaydi, faqat bor yoki yo'qligi. */
import { reactive } from 'vue'
import { get, post, put } from '../api/client'
import type { Tab } from '../stores/tabs'
import { authHeader } from './auth'
import type { ScriptResult } from './scripts'

export interface AiCfg { enabled: boolean; base_url: string; model: string; ca_file: string; allow_external: boolean; has_api_key: boolean; external: boolean }
export interface McpCfg { enabled: boolean; collections: string[]; allow_writes: boolean }
export interface TelegramCfg { enabled: boolean; chat_id: string; has_bot_token: boolean }
export type Section = 'ai' | 'mcp' | 'telegram'

export const integrations = reactive({
  loaded: false,
  ai: { enabled: false, base_url: '', model: '', ca_file: '', allow_external: false, has_api_key: false, external: false } as AiCfg,
  mcp: { enabled: false, collections: [], allow_writes: false } as McpCfg,
  telegram: { enabled: false, chat_id: '', has_bot_token: false } as TelegramCfg,
  mcp_setup: { command: '', json: '' },
})
export async function loadIntegrations() { Object.assign(integrations, await get('/api/integrations'), { loaded: true }) }

// Saqlashlar navbat bilan: kech kelgan javob yangi holatni bosib ketmasin
let chain: Promise<unknown> = Promise.resolve()
export function saveIntegration(sec: Section, patch: Record<string, unknown>): Promise<void> {
  const run = chain.then(async () => { Object.assign(integrations, await put(`/api/integrations/${sec}`, patch)) })
  chain = run.catch(() => {})
  return run
}

export type AiKind = 'tests' | 'explain'
export interface AiAnswer { code?: string; problem?: string | null; text?: string; truncated?: boolean }

const bodyText = (v: unknown) => (typeof v === 'string' ? v : v === undefined ? '' : JSON.stringify(v))
/** AI'ga ketadigan ma'lumot: qoralamadagi matn ({{o'zgaruvchi}}lar ochilmagan holda). Auth qiymati yuborilmaydi, faqat turi; qolgan sirlarni server yashiradi. */
export function aiPayload(tab: Tab, kind: AiKind) {
  const d = tab.draft!, r = tab.response ?? {}, sc = r.scripts as ScriptResult | null | undefined
  const m = d.body.mode
  const fields = () => d.body.fields.filter(f => f.enabled && f.key).map(f => `${f.key}=${f.kind === 'file' ? '(fayl)' : f.value}`).join('&')
  const body = m === 'raw' || m === 'json' ? d.body.raw : m === 'graphql' ? d.body.gql.query : m === 'form' || m === 'multipart' ? fields() : m === 'binary' ? '(fayl)' : ''
  return {
    kind,
    request: { method: d.method, url: d.url, headers: Object.fromEntries(d.headers.filter(h => h.enabled && h.key.trim()).map(h => [h.key, h.value])), body, auth_type: authHeader(d.auth) || d.auth.type === 'inherit' ? d.auth.type : '' },
    response: { status: r.status, time_ms: r.time == null ? null : Math.round(r.time * 1000), headers: r.resp_headers ?? {}, body: r.binary ? '(binary javob)' : bodyText(r.response) },
    failed_tests: [...(sc?.tests ?? []).filter(t => !t.passed && !t.skipped).map(t => ({ name: t.name, error: t.error?.message ?? '' })), ...(sc?.errors ?? []).map(e => ({ name: 'Skript xatosi', error: e.message }))],
  }
}
export const askAi = (tab: Tab, kind: AiKind): Promise<AiAnswer> => post('/api/ai/ask', aiPayload(tab, kind))

/** Taklif qilingan testlar mavjud skript oxiriga qo'shiladi: hech narsa o'chmaydi. */
export const appendTests = (existing: string, code: string) => (existing.trim() ? existing.replace(/\s+$/, '') + '\n\n' : '') + code.trim() + '\n'
