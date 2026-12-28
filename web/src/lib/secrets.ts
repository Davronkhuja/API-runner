/** Maxfiy (`secret`) o'zgaruvchilar diskda macOS Keychain'dagi kalit bilan shifrlanadi. Ochilmagan qiymat serverdan `enc:v1:…` holida keladi. */
import { ref } from 'vue'
import { get, post } from '../api/client'

export interface SecretsStatus { mode: 'keychain' | 'plain' | 'none'; plain: number; sealed: number; locked: number; message: string; backup: string | null }

export const isSealed = (v: unknown) => typeof v === 'string' && /^enc:v1:[0-9a-f]{8}:[A-Za-z0-9+/]+={0,2}$/.test(v)
export const secretsStatus = ref<SecretsStatus | null>(null)

export async function loadSecrets() { try { secretsStatus.value = await get('/api/secrets') } catch { secretsStatus.value = null } }
/** Keychain qulfi ochilgach. Qaytaradi: hamma qiymat ochildimi. */
export async function retrySecrets() { const s: SecretsStatus = await post('/api/secrets/retry'); secretsStatus.value = s; return !s.locked && !(s.mode === 'keychain' && s.plain) }

export function describeSecrets(s: SecretsStatus): string {
  if (s.mode === 'none') return "Bu tizimda macOS Keychain yo'q: «secret» turidagi qiymatlar diskda ochiq matnda saqlanadi."
  if (s.mode === 'plain') return "Shifrlash o'chirilgan: «secret» turidagi qiymatlar diskda ochiq matnda saqlanadi. Yoqish: python3 -m apirunner secrets on"
  if (s.locked) return `${s.locked} ta «secret» qiymat ochilmadi: Keychain qulflangan yoki kalit boshqa kompyuterda. Qiymatlar diskda shifrlangan holda turibdi, yo'qolmagan.`
  if (s.plain) return `${s.plain} ta «secret» qiymat hali ochiq matnda: Keychain javob bermadi. Qayta urinib ko'ring.`
  return "«Secret» turidagi qiymatlar diskda shifrlangan, kaliti macOS Keychain'da."
}
