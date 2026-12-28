import { describe, expect, it } from 'vitest'
import { authHeaderRow, decodeBasic, parseAuthValue, schemeOf } from './authheader'

const b64 = (s: string) => btoa(unescape(encodeURIComponent(s)))

describe('authheader', () => {
  it('Basic tokenni login/parolga ajratadi', () => {
    expect(decodeBasic('Basic ' + b64('sys_user:p@ss:word'))).toEqual({ user: 'sys_user', pass: 'p@ss:word' })
    expect(decodeBasic(b64('ali:123'))).toEqual({ user: 'ali', pass: '123' })        // faqat token
    expect(decodeBasic('basic   ' + b64('a:b'))).toEqual({ user: 'a', pass: 'b' })    // registr va bo'shliqlar
    expect(decodeBasic('Basic ' + b64("o'zbek:Parol№1"))).toEqual({ user: "o'zbek", pass: 'Parol№1' })   // UTF-8
  })
  it('noto\'g\'ri tokenni rad etadi', () => {
    expect(decodeBasic('Basic !!!')).toBeNull()
    expect(decodeBasic('Basic ' + b64('kolonsiz'))).toBeNull()
    expect(decodeBasic('Basic {{token}}')).toBeNull()
    expect(decodeBasic('')).toBeNull()
  })
  it('header qiymatidan turini aniqlaydi', () => {
    expect(parseAuthValue('Bearer abc.def')).toEqual({ type: 'bearer', token: 'abc.def' })
    expect(parseAuthValue('bearer {{token}}')).toEqual({ type: 'bearer', token: '{{token}}' })
    expect(parseAuthValue('Basic ' + b64('u:p'))).toEqual({ type: 'basic', user: 'u', pass: 'p' })
    expect(parseAuthValue('Digest username="x"')).toBeNull()
    expect(parseAuthValue('Basic zzz')).toBeNull()
  })
  it('yoqilgan Authorization qatorini topadi', () => {
    const rows = [{ key: 'Accept', value: '*/*', enabled: true }, { key: 'authorization', value: 'Bearer x', enabled: false }, { key: 'Authorization ', value: 'Bearer y', enabled: true }]
    expect(authHeaderRow(rows)?.value).toBe('Bearer y')
    expect(authHeaderRow([{ key: 'Authorization', value: '  ', enabled: true }])).toBeUndefined()
    expect(schemeOf('basic abc')).toBe('Basic')
  })
})
