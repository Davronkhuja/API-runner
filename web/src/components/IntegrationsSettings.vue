<script setup lang="ts">
/** Sozlamalar → AI va integratsiyalar: AI yordamchi, Claude uchun MCP server, Telegram va fon monitori. Hammasi sukut bo'yicha o'chiq. */
import { onMounted, reactive, ref } from 'vue'
import { get, post, put } from '../api/client'
import { integrations as it, loadIntegrations, saveIntegration, type Section } from '../lib/integrations'
import { useTree } from '../stores/tree'
import { showToast } from '../lib/ui'

const tree = useTree()
const err = reactive<Record<string, string>>({}), ok = reactive<Record<string, string>>({}), busy = ref('')
const models = ref<string[]>([]), chats = ref<{ id: string; name: string }[]>([])
const apiKey = ref(''), botToken = ref('')
interface Service { supported: boolean; installed: boolean; current: boolean; holder: { pid?: number; mode?: string } | null }
const svc = ref<Service | null>(null)

/** Bitta amal: xato va natija shu bo'limda ko'rinadi. */
async function act(sec: string, name: string, fn: () => Promise<string | void>) {
  err[sec] = ''; ok[sec] = ''; busy.value = name
  try { ok[sec] = (await fn()) || '' } catch (e: any) { err[sec] = e.message || 'Server javob bermadi' } finally { busy.value = '' }
}
const save = (sec: Section, patch: Record<string, unknown>) => act(sec, '', async () => { await saveIntegration(sec, patch); return '✓ Saqlandi' })
/** Belgi: server rad etsa (masalan manzil kiritilmagan), belgi eski holatiga qaytadi. */
async function check(e: Event, sec: Section, key: string) {
  const box = e.target as HTMLInputElement
  await save(sec, { [key]: box.checked })
  box.checked = (it[sec] as any)[key]
}
const val = (e: Event) => (e.target as HTMLInputElement).value
async function saveSecret(sec: 'ai' | 'telegram') {
  const box = sec === 'ai' ? apiKey : botToken, v = box.value.trim()
  if (!v) return
  await save(sec, { [sec === 'ai' ? 'api_key' : 'bot_token']: v })
  if (!err[sec]) box.value = ''
}
const clearSecret = (sec: 'ai' | 'telegram') => save(sec, { [sec === 'ai' ? 'api_key' : 'bot_token']: '', ...(sec === 'telegram' ? { enabled: false } : {}) })
const getModels = () => act('ai', 'models', async () => { models.value = (await get('/api/ai/models')).models; return models.value.length ? `${models.value.length} ta model topildi, ro'yxatdan tanlang` : "Server model ro'yxatini bo'sh qaytardi" })
const testAi = () => act('ai', 'ai', async () => `✓ Model javob berdi: ${(await post('/api/ai/test')).reply}`)
const findChats = () => act('telegram', 'chats', async () => {
  chats.value = (await get('/api/telegram/chats')).chats
  return chats.value.length ? 'Kerakli chatni tanlang' : "Chat topilmadi. Telegram'da botingizga /start yozing (guruh bo'lsa, botni guruhga qo'shib xabar yozing), keyin qayta bosing."
})
const testTg = () => act('telegram', 'tg', async () => { await post('/api/telegram/test'); return "✓ Sinov xabari yuborildi" })
function toggleCol(id: string, on: boolean) { return save('mcp', { collections: on ? [...it.mcp.collections, id] : it.mcp.collections.filter(x => x !== id) }) }
const copy = (t: string) => { navigator.clipboard?.writeText(t); showToast('Nusxalandi', 'success') }
async function setService(enabled: boolean) {
  await act('service', 'service', async () => { svc.value = await put('/api/monitor-service', { enabled }); return enabled ? '✓ Fon xizmati yoqildi' : "Fon xizmati o'chirildi" })
}
async function load() {
  await act('load', '', loadIntegrations)
  svc.value = await get('/api/monitor-service').catch(() => null)
}
onMounted(load)
</script>

<template>
  <h4 id="s-integrations">AI va integratsiyalar</h4>
  <p class="muted int-text">Hammasi sukut bo'yicha o'chiq va siz yoqmaguningizcha hech qayerga ulanmaydi. Kalit va tokenlar faqat shu kompyuterda saqlanadi, workspace eksportiga kirmaydi.</p>
  <p v-if="err.load" class="state-error int-msg" role="alert" data-testid="int-load-error">{{ err.load }} <button class="sm" @click="load">Qayta urinish</button></p>

  <fieldset class="int-box" data-testid="int-ai">
    <legend>AI yordamchi</legend>
    <p class="muted int-text">Javobdan testlar yozadi va xatoni tushuntiradi. OpenAI bilan mos har qanday lokal server ishlaydi: vLLM, Ollama, LM Studio, Open WebUI. So'rov va javob matni modelga yuboriladi; tokenlar, parollar va maxfiy o'zgaruvchilar avval yashiriladi.</p>
    <label class="bf"><span class="bl">Server manzili</span><input :value="it.ai.base_url" placeholder="http://127.0.0.1:8000/v1" spellcheck="false" data-testid="ai-url" @change="save('ai', { base_url: val($event) })"></label>
    <span class="muted int-hint">Ollama: <code>http://127.0.0.1:11434/v1</code> · Open WebUI: <code>https://server/api</code></span>
    <label v-if="it.ai.external" class="int-chk int-warn"><input type="checkbox" :checked="it.ai.allow_external" data-testid="ai-external" @change="check($event, 'ai', 'allow_external')"><span><b>Bu manzil ichki tarmoqda emas.</b> So'rov va javoblar shu serverga yuborilishiga roziman.</span></label>
    <div class="int-row">
      <label class="bf"><span class="bl">Model</span><input :value="it.ai.model" list="ai-models" placeholder="model nomi" spellcheck="false" data-testid="ai-model" @change="save('ai', { model: val($event) })"></label>
      <button data-testid="ai-models-get" :disabled="!it.ai.base_url || !!busy" @click="getModels">{{ busy === 'models' ? 'Olinmoqda…' : 'Modellarni olish' }}</button>
      <datalist id="ai-models"><option v-for="m in models" :key="m" :value="m" /></datalist>
    </div>
    <div class="int-row">
      <label class="bf"><span class="bl">API kalit (kerak bo'lsa)</span><input v-model="apiKey" type="password" autocomplete="off" :placeholder="it.ai.has_api_key ? '•••••• saqlangan' : 'kalitsiz'" data-testid="ai-key" @change="saveSecret('ai')"></label>
      <button v-if="it.ai.has_api_key" data-testid="ai-key-clear" @click="clearSecret('ai')">Kalitni o'chirish</button>
    </div>
    <label class="bf"><span class="bl">CA sertifikat fayli (ichki HTTPS uchun, ixtiyoriy)</span><input :value="it.ai.ca_file" placeholder="/yo'l/root.crt" spellcheck="false" data-testid="ai-ca" @change="save('ai', { ca_file: val($event) })"></label>
    <div class="int-row">
      <label class="int-chk"><input type="checkbox" :checked="it.ai.enabled" data-testid="ai-enabled" @change="check($event, 'ai', 'enabled')"><b>Yoqilgan</b></label>
      <button data-testid="ai-test" :disabled="!it.ai.base_url || !it.ai.model || !!busy" @click="testAi">{{ busy === 'ai' ? 'Tekshirilmoqda…' : 'Ulanishni tekshirish' }}</button>
    </div>
    <p v-if="err.ai" class="state-error int-msg" role="alert" data-testid="ai-err">{{ err.ai }}</p>
    <p v-else class="saved-note" role="status" data-testid="ai-ok">{{ ok.ai || (it.ai.enabled ? "Javob panelida «AI» tugmasi ko'rinadi" : "O'zgarishlar avtomatik saqlanadi") }}</p>
  </fieldset>

  <fieldset class="int-box" data-testid="int-mcp">
    <legend>Claude uchun MCP server</legend>
    <p class="muted int-text">Claude Code yoki Claude Desktop saqlangan so'rovlaringizni ko'radi va o'zi ishga tushiradi. Faqat belgilangan collection'lar ochiladi va sukut bo'yicha faqat GET, HEAD, OPTIONS yuboriladi. Javoblar Claude'ga, ya'ni Anthropic serverlariga ketadi; topilgan tokenlar yashiriladi, lekin javobdagi shaxsiy ma'lumot ketishi mumkin.</p>
    <div class="bf"><span class="bl">Claude ko'radigan collection'lar</span>
      <div class="int-cols" data-testid="mcp-cols">
        <label v-for="m in tree.metas" :key="m.id" class="int-chk"><input type="checkbox" :checked="it.mcp.collections.includes(m.id)" :data-id="m.id" data-testid="mcp-col" @change="toggleCol(m.id, ($event.target as HTMLInputElement).checked)"><span>{{ m.name }}</span></label>
        <span v-if="!tree.metas.length" class="muted">Collection yo'q</span>
      </div></div>
    <label class="int-chk"><input type="checkbox" :checked="it.mcp.allow_writes" data-testid="mcp-writes" @change="check($event, 'mcp', 'allow_writes')"><span>POST, PUT, PATCH, DELETE'ga ham ruxsat, faqat «test/dev host»larga (Xavfsizlik bo'limidagi ro'yxat)</span></label>
    <label class="int-chk"><input type="checkbox" :checked="it.mcp.enabled" data-testid="mcp-enabled" @change="check($event, 'mcp', 'enabled')"><b>Yoqilgan</b></label>
    <template v-if="it.mcp.enabled">
      <p v-if="!it.mcp.collections.length" class="int-warn int-msg" data-testid="mcp-none">Hali collection belgilanmagan, Claude hech narsani ko'rmaydi.</p>
      <div class="bf"><span class="bl">Claude Code: terminalda bir marta bajaring</span><div class="int-row"><code class="int-code" data-testid="mcp-cmd">{{ it.mcp_setup.command }}</code><button class="sm" aria-label="Nusxa: Claude Code buyrug'i" data-testid="mcp-cmd-copy" @click="copy(it.mcp_setup.command)">Nusxa</button></div></div>
      <div class="bf"><span class="bl">Claude Desktop: Settings → Developer → Edit Config (boshqa serverlar bo'lsa, faqat «api-runner» qismini qo'shing)</span><div class="int-row"><pre class="int-code" tabindex="0" role="region" aria-label="Claude Desktop sozlamasi" data-testid="mcp-json">{{ it.mcp_setup.json }}</pre><button class="sm" aria-label="Nusxa: Claude Desktop sozlamasi" @click="copy(it.mcp_setup.json)">Nusxa</button></div></div>
    </template>
    <p v-if="err.mcp" class="state-error int-msg" role="alert" data-testid="mcp-err">{{ err.mcp }}</p>
    <p v-else class="saved-note" role="status" data-testid="mcp-ok">{{ ok.mcp || "O'zgarishlar avtomatik saqlanadi" }}</p>
  </fieldset>

  <fieldset id="s-telegram" class="int-box" data-testid="int-telegram">
    <legend>Monitor: Telegram va fon rejimi</legend>
    <p class="muted int-text">Monitor yiqilganda bitta, tiklanganda yana bitta xabar keladi. Xabarda monitor nomi, yiqilgan so'rov va testlar nomi, status bo'ladi; header, token va javob matni yuborilmaydi. Har bir monitorda Telegram alohida belgilanadi.</p>
    <div class="int-row">
      <label class="bf"><span class="bl">Bot tokeni (@BotFather beradi)</span><input v-model="botToken" type="password" autocomplete="off" :placeholder="it.telegram.has_bot_token ? '•••••• saqlangan' : '123456:ABC…'" data-testid="tg-token" @change="saveSecret('telegram')"></label>
      <button v-if="it.telegram.has_bot_token" data-testid="tg-token-clear" @click="clearSecret('telegram')">Tokenni o'chirish</button>
    </div>
    <div class="int-row">
      <label class="bf"><span class="bl">Chat ID</span><input :value="it.telegram.chat_id" placeholder="123456789 yoki @kanal" spellcheck="false" data-testid="tg-chat" @change="save('telegram', { chat_id: val($event) })"></label>
      <button data-testid="tg-find" :disabled="!it.telegram.has_bot_token || !!busy" @click="findChats">{{ busy === 'chats' ? 'Qidirilmoqda…' : "Chat'ni topish" }}</button>
    </div>
    <div v-if="chats.length" class="int-row" data-testid="tg-chats"><button v-for="c in chats" :key="c.id" class="sm" data-testid="tg-pick" @click="chats = []; save('telegram', { chat_id: c.id })">{{ c.name }}</button></div>
    <div class="int-row">
      <label class="int-chk"><input type="checkbox" :checked="it.telegram.enabled" data-testid="tg-enabled" @change="check($event, 'telegram', 'enabled')"><b>Yoqilgan</b></label>
      <button data-testid="tg-test" :disabled="!it.telegram.has_bot_token || !it.telegram.chat_id || !!busy" @click="testTg">Sinov xabari</button>
    </div>
    <p v-if="err.telegram" class="state-error int-msg" role="alert" data-testid="tg-err">{{ err.telegram }}</p>
    <p v-else class="saved-note" role="status" data-testid="tg-ok">{{ ok.telegram || "O'zgarishlar avtomatik saqlanadi" }}</p>
    <div v-if="svc" class="int-service" data-testid="svc">
      <label class="int-chk"><input type="checkbox" :checked="svc.installed" :disabled="!svc.supported || !!busy" data-testid="svc-enabled" @change="setService(($event.target as HTMLInputElement).checked)"><span><b>Ilova yopiq bo'lsa ham tekshirsin</b><br><span class="muted">macOS fon xizmati; kompyuterga kirganingizda o'zi ishga tushadi. Kompyuter uxlab yotganda tekshiruv bo'lmaydi.</span></span></label>
      <p v-if="!svc.supported" class="muted int-msg" data-testid="svc-unsupported">Bu tizimda mavjud emas: fon xizmati hozircha faqat macOS'da o'rnatiladi.</p>
      <p v-else-if="svc.installed && !svc.current" class="int-warn int-msg" data-testid="svc-stale">Fon xizmati eski joydagi ilovaga qaragan. <button class="sm" @click="setService(true)">Yangilash</button></p>
      <p v-if="svc.holder" class="muted int-msg" data-testid="svc-holder">Monitorlarni hozir {{ svc.holder.mode === 'background' ? 'fon xizmati' : 'ochiq turgan ilova' }} yurgizyapti.</p>
      <p v-if="err.service" class="state-error int-msg" role="alert" data-testid="svc-err">{{ err.service }}</p>
      <p v-else-if="ok.service" class="saved-note" role="status">{{ ok.service }}</p>
    </div>
  </fieldset>
</template>
