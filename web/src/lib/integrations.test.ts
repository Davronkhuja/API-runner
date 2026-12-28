import { describe, expect, it } from 'vitest'
import { newDraft } from './draft'
import { aiPayload, appendTests } from './integrations'

const tab = (over: any = {}) => ({ draft: { ...newDraft('x'), url: 'https://a.test/v1?key={{k}}', ...over.draft }, response: over.response }) as any

describe('aiPayload', () => {
  it("auth qiymatini emas, faqat turini yuboradi", () => {
    const t = tab(); t.draft.auth.type = 'bearer'; t.draft.auth.token = 'maxfiy-token'
    const p = aiPayload(t, 'tests')
    expect(p.request.auth_type).toBe('bearer')
    expect(JSON.stringify(p)).not.toContain('maxfiy-token')
  })
  it("o'zgaruvchilarni ochmaydi, o'chirilgan header'ni qo'shmaydi", () => {
    const t = tab({ draft: { headers: [{ key: 'A', value: '{{x}}', enabled: true }, { key: 'B', value: 'b', enabled: false }] } })
    const p = aiPayload(t, 'explain')
    expect(p.request.url).toContain('{{k}}')
    expect(p.request.headers).toEqual({ A: '{{x}}' })
  })
  it("yiqilgan testlar va binary javob", () => {
    const o = { kind: 'test', scope: 'request', name: '', id: '' }
    const p = aiPayload(tab({ response: { status: 500, time: 0.0124, binary: true, response: 'zzz', scripts: { tests: [{ name: 'a', passed: false, skipped: false, error: { message: 'm' }, origin: o }, { name: 'b', passed: true, skipped: false, error: null, origin: o }], errors: [] } } }), 'explain')
    expect(p.failed_tests).toEqual([{ name: 'a', error: 'm' }])
    expect(p.response).toMatchObject({ status: 500, time_ms: 12, body: '(binary javob)' })
  })
})
describe('appendTests', () => {
  it("mavjud skriptni saqlab, oxiriga qo'shadi", () => {
    expect(appendTests('eski()\n\n', 'yangi()')).toBe('eski()\n\nyangi()\n')
    expect(appendTests('', ' yangi() ')).toBe('yangi()\n')
  })
})
