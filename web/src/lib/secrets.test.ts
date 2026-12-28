import { describe, expect, it } from 'vitest'
import { describeSecrets, isSealed, type SecretsStatus } from './secrets'
import { layer, type VarMap } from './scope'

const S = 'enc:v1:0a1b2c3d:QUJDRA=='
const st = (o: Partial<SecretsStatus>): SecretsStatus => ({ mode: 'keychain', plain: 0, sealed: 0, locked: 0, message: '', backup: null, ...o })

describe('secrets', () => {
  it('shifrlangan qiymatni taniydi', () => {
    expect(isSealed(S)).toBe(true)
    for (const v of ['', 'enc:v1:', 'enc:v1:token', 'enc', null, undefined, S + ' ']) expect(isSealed(v)).toBe(false)
  })
  it("ochilmagan qiymat so'rovga tushmaydi, pastki scope'dagi qiymatni ham to'smaydi", () => {
    const out: VarMap = {}
    layer(out, [{ key: 't', value: 'global' }], 'Globals')
    layer(out, [{ key: 't', value: 'x', current: S, type: 'secret' }, { key: 'u', value: S, type: 'secret' }, { key: 'k', value: 'v' }], 'Environment')
    expect(out.t.value).toBe('global')
    expect(out.u).toBeUndefined()
    expect(out.k.value).toBe('v')
  })
  it('holat matni', () => {
    expect(describeSecrets(st({ sealed: 2 }))).toContain('Keychain')
    expect(describeSecrets(st({ locked: 2 }))).toContain("2 ta «secret» qiymat ochilmadi")
    expect(describeSecrets(st({ plain: 1 }))).toContain('ochiq matnda')
    expect(describeSecrets(st({ mode: 'none' }))).toContain("yo'q")
  })
})
