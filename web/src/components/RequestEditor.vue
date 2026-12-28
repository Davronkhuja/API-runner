<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useTabs, type Tab } from '../stores/tabs'
import { useWorkspace } from '../stores/workspace'
import { useHistory } from '../stores/history'
import { cancelSend, sendTab, saveTab } from '../lib/actions'
import { fmtBytes, showToast } from '../lib/ui'
import { layout } from '../lib/view'
import { clampPane, drag, HANDLE, loadJSON, MIN_PANE, MIN_REQ, MIN_REQ_SIDE, MIN_RESP_SIDE, saveJSON } from '../lib/resize'
import KvTable from './KvTable.vue'
import DocsPanel from './DocsPanel.vue'
import ProtocolPanel from './ProtocolPanel.vue'
import GraphqlPanel from './GraphqlPanel.vue'
import { useProtocols } from '../stores/protocols'
import CodeEditor from './CodeEditor.vue'
import ResponsePanel from './ResponsePanel.vue'
import SettingsForm from './SettingsForm.vue'
import ScriptsPanel from './ScriptsPanel.vue'
import InlineName from './InlineName.vue'
import { nameWarning, renameNode, suggestName, validateName } from '../lib/rename'
import { saveAsHandler } from '../lib/actions'
import { useWorkspace as _ws } from '../stores/workspace'
import BatchPanel from './BatchPanel.vue'
import { jsonError } from '../lib/jsonlint'
import { composeUrl, emptyKV, RAW_CT, paramsFromUrl, syncPathVars } from '../lib/draft'
import { fileInfo, guessType, isMissing, refreshFileInfo, uploadFile } from '../lib/files'
import { authSource, effectiveAuth, folderPath, scopedVars } from '../lib/scope'
import { useTree } from '../stores/tree'
import Icon from './Icon.vue'
import UrlEditor from './UrlEditor.vue'
import Dialog from './Dialog.vue'
import AuthEditor from './AuthEditor.vue'
import { authHeaderRow, parseAuthValue, schemeOf } from '../lib/authheader'
import { emptyAuth } from '../lib/auth'
import { applyCurlToDraft, parseCurl } from '../lib/curl'
import { generate, LANGS, snipReqFromDraft, type Lang } from '../lib/snippets'
import { esc, highlightCurl } from '../lib/highlight'

const props = defineProps<{ tab: Tab }>()
const wsStore = _ws()
const tabs = useTabs(), ws = useWorkspace(), hist = useHistory()
const d = computed(() => props.tab.draft!)
const section = computed({ get: () => props.tab.activeSection ?? 'params', set: v => (props.tab.activeSection = v) })
const touch = () => tabs.touch(props.tab.id)
const curlOpen = ref(false)
const protos = useProtocols()
const isProto = computed(() => d.value.protocol !== 'http')
const plive = computed(() => ['connecting', 'open', 'reconnecting'].includes(protos.conns[props.tab.id]?.status ?? 'idle'))
const methodSel = computed(() => (d.value.protocol === 'ws' ? 'WS' : d.value.protocol === 'sse' ? 'SSE' : d.value.method))
function onMethodSel(e: Event) {
  const v = (e.target as HTMLSelectElement).value
  if (v === 'WS' || v === 'SSE') { d.value.protocol = v === 'WS' ? 'ws' : 'sse'; d.value.method = 'GET'; if (!d.value.url.trim()) d.value.url = v === 'WS' ? 'ws://' : '' }
  else { d.value.protocol = 'http'; d.value.method = v }
  onMethodChange(); touch()
}
const docsOpen = computed({ get: () => !!props.tab.state?.docsOpen, set: v => { (props.tab.state ??= {}).docsOpen = v; tabs.persistSoon() } })
const sendMenu = ref(false)
const sendSplit = ref<HTMLElement>()
function onDocDown(e: Event) { if (!sendSplit.value?.contains(e.target as Node)) sendMenu.value = false }
watch(sendMenu, v => { if (v) document.addEventListener('pointerdown', onDocDown); else document.removeEventListener('pointerdown', onDocDown) })
onBeforeUnmount(() => document.removeEventListener('pointerdown', onDocDown))
/** Skript xatolari + muvaffaqiyatsiz testlar (qator belgilash uchun). */
const scriptIssues = computed(() => {
  const sc = props.tab.response?.scripts
  return sc ? [...(sc.errors ?? []), ...(sc.tests ?? []).filter((t: any) => !t.passed && t.error).map((t: any) => ({ ...t.error, origin: t.origin }))] : []
})
const SECTIONS = ['params', 'headers', 'auth', 'body', 'scripts', 'settings', 'batch'] as const
const onSectionKey = (e: KeyboardEvent) => {
  const i = SECTIONS.indexOf(section.value as any), n = SECTIONS.length
  const to = e.key === 'ArrowRight' ? SECTIONS[(i + 1) % n] : e.key === 'ArrowLeft' ? SECTIONS[(i - 1 + n) % n] : null
  if (to) { e.preventDefault(); section.value = to; nextTick(() => document.querySelector<HTMLElement>(`[data-section=${to}]`)?.focus()) }
}
const tree = useTree()
const [refCid, refId] = (props.tab.ref ?? '').split(':') as [string, string | undefined]
const renamingCrumb = ref(false)
watch(() => tabs.renameRequest, id => { if (id === props.tab.id) { tabs.renameRequest = null; if (props.tab.ref) renamingCrumb.value = true; else askSave() } })
const askSave = () => { saveAsHandler.fn?.(props.tab) }
const crumbs = computed(() => {
  const [cid, id] = (props.tab.ref ?? '').split(':')
  const col = cid ? tree.cols[cid] : undefined
  if (!col) return ['Saqlanmagan so\'rov', d.value.name || 'Yangi so\'rov']
  return [col.info.name, ...folderPath(col, id).map(f => f.name), (tree.findItem(cid, id) as any)?.name ?? d.value.name]
})
const counts = computed(() => ({
  params: d.value.params.filter(p => p.enabled && p.key.trim()).length, headers: d.value.headers.filter(h => h.enabled && h.key.trim()).length,
  auth: 0, body: 0, settings: Object.keys(d.value.settings ?? {}).length, batch: 0,
} as Record<string, number>))
// URL maydoni — bir qatorli CodeMirror (UrlEditor); {{o'zgaruvchi}} chiplari shu yerdan baholanadi
const chipTip = ref<{ text: string; x: number; y: number } | null>(null)
const urlEl = ref<InstanceType<typeof UrlEditor>>()
function urlVar(name: string) {
  const kv = scopedVars(props.tab.ref)[name]
  if (kv) return { ok: true, title: `${name} → ${kv.scope}: ${kv.secret ? '••••' : kv.value}` }
  return name.startsWith('$') ? { ok: true, title: `${name} → dinamik (har so'rovda yangi)` } : { ok: false, title: `${name} — aniqlanmagan o'zgaruvchi` }
}
watch(() => JSON.stringify(scopedVars(props.tab.ref)), () => nextTick(() => urlEl.value?.rebuild()))
const lang = ref<Lang>('curl')
const curlText = computed(() => {
  if (!curlOpen.value) return ''
  try { return generate(lang.value, snipReqFromDraft(d.value, props.tab.ref)) } catch (e: any) { return `// Kod hosil qilib bo'lmadi: ${e.message}` }
})
const curlHtml = computed(() => (lang.value === 'curl' ? highlightCurl(curlText.value) : esc(curlText.value)))
const snipLang = computed<'curl' | 'raw' | 'javascript'>(() => (lang.value === 'curl' ? 'curl' : ['fetch', 'axios', 'node'].includes(lang.value) ? 'javascript' : 'raw'))
const authSrc = computed(() => authSource(props.tab.ref))
// Qo'lda yozilgan Authorization header'i: Auth'ga ko'chirish taklifi va konflikt ogohlantirishi
const authRow = computed(() => authHeaderRow(d.value.headers))
const authRowParsed = computed(() => (authRow.value ? parseAuthValue(authRow.value.value) : null))
const authRowScheme = computed(() => (authRow.value ? schemeOf(authRow.value.value) || 'Authorization' : ''))
const authConflict = computed(() => !!authRow.value && effectiveAuth(d.value.auth, props.tab.ref).type !== 'none')
function moveAuthHeader() {
  const row = authRow.value, p = authRowParsed.value
  if (!row || !p) return
  d.value.auth = p.type === 'basic' ? { ...emptyAuth('basic'), user: p.user, pass: p.pass } : { ...emptyAuth('bearer'), token: p.token }
  const i = d.value.headers.indexOf(row)
  if (i >= 0) d.value.headers.splice(i, 1)
  if (!d.value.headers.some(h => !h.key && !h.value)) d.value.headers.push(emptyKV())
  touch()
  section.value = 'auth'
  showToast(`Authorization header Auth → ${p.type === 'basic' ? 'Basic Auth' : 'Bearer Token'} ga ko'chirildi`, 'success')
}
// {{o'zgaruvchi}} chiplari: scope va qiymat hoverda, aniqlanmagani qizil
const urlNames = computed(() => new Set([...d.value.url.matchAll(/\{\{\s*([^}]+?)\s*\}\}/g)].map(m => m[1])))
const extraVars = computed(() => usedVars.value.filter(v => !urlNames.value.has(v.name)))
const usedVars = computed(() => {
  const dd = d.value, text = [dd.url, dd.body.raw, ...dd.headers.flatMap(h => [h.key, h.value]), ...dd.params.flatMap(p => [p.key, p.value]), dd.auth.token, dd.auth.user, dd.auth.pass, dd.auth.custom].join('\n')
  const known = scopedVars(props.tab.ref)
  return [...new Set([...text.matchAll(/\{\{\s*([^}]+?)\s*\}\}/g)].map(m => m[1]))].map(name => {
    const v = known[name]
    if (v) return { name, ok: true, title: `${v.scope}: ${v.secret ? '••••' : v.value}` }
    if (name.startsWith('$')) return { name, ok: true, title: 'Dinamik o\'zgaruvchi (har so\'rovda yangi)' }
    return { name, ok: false, title: 'Aniqlanmagan o\'zgaruvchi' }
  })
})
const autoCT = computed(() => (d.value.body.mode === 'raw' && RAW_CT[d.value.body.rawLang ?? 'text']) || (({ json: 'application/json', graphql: 'application/json', binary: d.value.body.file.name ? guessType(d.value.body.file.name) : 'application/octet-stream', form: 'application/x-www-form-urlencoded', multipart: 'multipart/form-data' } as Record<string, string>)[d.value.body.mode] ?? ''))
const effectiveCT = computed(() => (d.value.body.mode === 'json' || d.value.body.mode === 'raw') && d.value.body.contentType ? d.value.body.contentType : autoCT.value)
function onEsc(e: KeyboardEvent) { if (e.key === 'Escape' && showHist.value) showHist.value = false }
onMounted(() => window.addEventListener('keydown', onEsc))
onBeforeUnmount(() => window.removeEventListener('keydown', onEsc))
// So'rov / javob ajratgichi: javob ulushi (foiz) har joylashuv uchun alohida saqlanadi; har ikki qism kamida 120px
const SPLIT_KEY = 'apirunner.split.v1'
const ratios = reactive(loadJSON<{ stack: number | null; side: number | null }>(SPLIT_KEY, { stack: null, side: null }))      // null — foydalanuvchi hali o'zgartirmagan
const workEl = ref<HTMLElement>(), workSize = ref(0), respMax = ref(false)
const mins = (): [number, number] => (layout.value === 'side' ? [MIN_RESP_SIDE, MIN_REQ_SIDE] : [MIN_PANE, MIN_REQ])
const avail = computed(() => Math.max(0, workSize.value - HANDLE))
// o'zgartirilmagan bo'lsa: javob bor — 50/50; hali javob yo'q — javob paneli ixcham (160px), so'rov muharriri ko'proq joy oladi
const ratio = computed(() => ratios[layout.value] ?? (props.tab.response ? 0.5 : (layout.value === 'side' ? 0.35 : 160 / Math.max(1, avail.value))))
const respPx = computed(() => clampPane(avail.value, ratio.value * avail.value, ...mins()))
const respStyle = computed(() => (respMax.value ? {} : layout.value === 'side' ? { flex: 'none', width: respPx.value + 'px' } : { flex: 'none', height: respPx.value + 'px' }))
let ro: ResizeObserver | undefined
const measure = () => { const w = workEl.value; if (w) workSize.value = layout.value === 'side' ? w.clientWidth : w.clientHeight }
onMounted(() => { measure(); ro = new ResizeObserver(measure); if (workEl.value) ro.observe(workEl.value) })
onBeforeUnmount(() => ro?.disconnect())
watch(layout, () => nextTick(measure))
const setResp = (px: number) => { ratios[layout.value] = avail.value ? clampPane(avail.value, px, ...mins()) / avail.value : 0.5 }
function startResize(e: PointerEvent) {
  const start = respPx.value
  respMax.value = false
  drag(e, layout.value === 'side' ? 'x' : 'y', d => setResp(start - d), () => saveJSON(SPLIT_KEY, ratios))
}
function nudge(delta: number) { respMax.value = false; setResp(respPx.value + delta); saveJSON(SPLIT_KEY, ratios) }
function resetSplit() { respMax.value = false; ratios[layout.value] = 0.5; saveJSON(SPLIT_KEY, ratios) }
function copyCurl() { navigator.clipboard?.writeText(curlText.value); showToast('Nusxalandi', 'success') }
function beautify() {
  const err = jsonError(d.value.body.raw)
  if (err) { showToast(`JSON noto'g'ri — ${err.line}-qator, ${err.col}-ustun: ${err.message}`, 'warn', 5000); return }
  try { d.value.body.raw = JSON.stringify(JSON.parse(d.value.body.raw), null, 2); touch() } catch { showToast('JSON noto\'g\'ri — formatlab bo\'lmadi', 'warn') }
}
const showHist = ref(false)
// «Bekor qilish» darhol emas, 0,4 s dan keyin chiqadi: ikki marta bosish so'rovni bekor qilib yubormasin, tez javobda tugma miltillamasin
const canCancel = ref(false)
let cancelTimer: ReturnType<typeof setTimeout> | undefined
watch(() => [props.tab.id, !!props.tab.response?.loading], () => {
  clearTimeout(cancelTimer); canCancel.value = false
  if (props.tab.response?.loading) cancelTimer = setTimeout(() => (canCancel.value = true), 400)
}, { immediate: true })
onBeforeUnmount(() => clearTimeout(cancelTimer))
const hideHist = () => { setTimeout(() => (showHist.value = false), 150) }
const reqEl = ref<HTMLElement>(), respEl = ref<HTMLElement>()
const binInput = ref<HTMLInputElement>()
const binOver = ref(false)
async function setBinary(f: File) {
  try { const u = await uploadFile(f); d.value.body.file = { path: u.ref, name: u.name }; touch() }
  catch (e: any) { showToast('Fayl yuklanmadi: ' + (e?.message ?? ''), 'error') }
}
async function pickBinary(e: Event) {
  const el = e.target as HTMLInputElement, f = el.files?.[0]
  el.value = ''
  if (f) await setBinary(f)
}
function onBinDrop(e: DragEvent) { binOver.value = false; const f = e.dataTransfer?.files?.[0]; if (f) setBinary(f) }
const binMissing = computed(() => !!d.value.body.file.path && isMissing(d.value.body.file.path))
const binSize = computed(() => { const i = fileInfo[d.value.body.file.path]; return i ? fmtBytes(i.size) : '' })
watch(() => d.value.body.mode === 'binary' ? d.value.body.file.path : '', p => { if (p) refreshFileInfo([p]) }, { immediate: true })

/** Params'dagi 📎 / sudrab tashlash: fayl Body → form-data'ga yangi File qatori bo'lib qo'shiladi (kalit — Params qatori nomi, bo'sh bo'lsa "file"). */
async function attachToBody(i: number, files: File[]) {
  if (!files.length) return
  try {
    const row = i >= 0 ? d.value.params[i] : null
    const key = row?.key?.trim() || 'file'
    const up = []
    for (const f of files) up.push(await uploadFile(f))
    const fields = d.value.body.mode === 'multipart' ? d.value.body.fields.filter(f => f.key || f.value || f.files?.length) : []
    for (const u of up) fields.push({ key, value: '', enabled: true, kind: 'file', files: [{ ref: u.ref, name: u.name }] })
    fields.push(emptyKV())
    d.value.body.fields = fields
    d.value.body.mode = 'multipart'
    if (row) d.value.params.splice(i, 1)
    d.value.url = composeUrl(d.value.url, d.value.params)
    touch(); section.value = 'body'
    showToast("Fayl Body → form-data'ga qo'shildi", 'success')
  } catch (e: any) { showToast('Fayl yuklanmadi: ' + (e?.message ?? ''), 'error') }
}

// Body turi: segmentli tugmalar (maketdagidek). "raw" segmenti JSON/Text formatini alohida select bilan tanlaydi.
const BODY_SEGS = [{ id: 'none', label: 'none' }, { id: 'multipart', label: 'form-data' }, { id: 'form', label: 'urlencoded' }, { id: 'raw', label: 'raw' }, { id: 'binary', label: 'binary' }, { id: 'graphql', label: 'GraphQL' }] as const
const segOn = (id: string) => (id === 'raw' ? d.value.body.mode === 'json' || d.value.body.mode === 'raw' : d.value.body.mode === id)
function setMode(id: (typeof BODY_SEGS)[number]['id']) {
  d.value.body.mode = id === 'raw' ? (d.value.body.mode === 'raw' ? 'raw' : 'json') : id
  touch()
}
// Matn muharrirlari (body raw/JSON/GraphQL, skriptlar) so'rov panelining qolgan balandligini to'liq egallaydi
const fillEditor = computed(() => section.value === 'scripts' || (section.value === 'body' && ['json', 'raw', 'graphql'].includes(d.value.body.mode)))
const ctEditable = computed(() => !['none', 'form', 'multipart', 'graphql'].includes(d.value.body.mode))
const ctEditing = ref(false), ctInput = ref<HTMLInputElement>()
async function editCt() { ctEditing.value = true; await nextTick(); ctInput.value?.focus() }
const fmt = computed(() => (d.value.body.mode === 'json' ? 'json' : (d.value.body.rawLang ?? 'text') === 'text' ? 'raw' : d.value.body.rawLang!))
function setFormat(v: string) {
  if (v === 'json') d.value.body.mode = 'json'
  else { d.value.body.mode = 'raw'; d.value.body.rawLang = v === 'raw' ? 'text' : (v as 'html' | 'javascript') }
  touch()
}
function stepMode(dir: number) {
  const i = BODY_SEGS.findIndex(m => segOn(m.id))
  setMode(BODY_SEGS[(i + dir + BODY_SEGS.length) % BODY_SEGS.length].id)
  nextTick(() => document.querySelector<HTMLElement>('[data-testid=body-mode] [aria-checked=true]')?.focus())
}
/** POST/PUT tanlanganda (tana hali tanlanmagan bo'lsa) — raw JSON sukut bo'yicha. */
function onMethodChange() {
  if ((d.value.method === 'POST' || d.value.method === 'PUT') && d.value.body.mode === 'none') d.value.body.mode = 'json'
  touch()
}

// URL ↔ Params ikki tomonlama sinxron
function onUrlInput() { d.value.params = paramsFromUrl(d.value.url, d.value.params); d.value.pathVars = syncPathVars(d.value.url, d.value.pathVars); touch() }
function onParamsChange() { d.value.url = composeUrl(d.value.url, d.value.params); touch() }
// cURL paste (to'liq parser — paritet bandi; hozir minimal)
function onUrlPaste(text: string, prevent: () => void) {
  const parsed = parseCurl(text)
  if (!parsed) return
  prevent()
  applyCurlToDraft(d.value, parsed)
  d.value.pathVars = syncPathVars(d.value.url, [])
  touch()
}
const urlHist = computed(() => hist.urls.map(h => h.payload).filter((p: any) => p?.url && p.url.toLowerCase().includes(d.value.url.toLowerCase())).slice(0, 8))

// Scroll holatini tabda saqlash/tiklash
watch(() => props.tab.id, async () => { await nextTick(); if (reqEl.value) reqEl.value.scrollTop = props.tab.scroll.req; if (respEl.value) respEl.value.scrollTop = props.tab.scroll.resp }, { immediate: true })
</script>

<template>
  <div style="display:flex;flex-direction:column;flex:1;min-height:0" data-testid="request-editor">
    <div class="crumbs" data-testid="crumbs">
      <template v-for="(c, i) in crumbs" :key="i"><span v-if="i">/</span>
        <InlineName v-if="i === crumbs.length - 1" v-model:editing="renamingCrumb" class="cur" testid="crumb-rename" :value="c" :unsaved="!tab.ref" :warn="v => nameWarning(refCid, refId ?? null, v)" :suggest="suggestName" :validate="v => validateName(refCid, refId ?? null, v)" :commit="v => renameNode(refCid, refId ?? null, v)" label="So'rov nomi" @unsaved="askSave" />
        <span v-else>{{ c }}</span></template>
      <div style="flex:1" />
      <button class="sm" data-testid="save" :disabled="!tab.dirty && !!tab.ref" aria-keyshortcuts="Control+S Meta+S" @click="saveTab(tab)"><Icon name="save" :size="14" />Saqlash <span class="muted" style="font-size:var(--fs-xs)">⌘S</span></button>
      <button class="sm" data-testid="docs-btn" :aria-pressed="docsOpen" title="Markdown tavsif (Docs)" @click="docsOpen = !docsOpen">Docs<span v-if="d.description?.trim()" class="dot-on" aria-label="tavsif bor" /></button>
      <button v-if="!isProto" class="sm" data-testid="curl-btn" title="Kod namunasi (cURL, Python, JS, Go, ...)" @click="curlOpen = true">&lt;/&gt; Kod</button>
    </div>
    <div class="urlbar" style="position:relative">
      <div class="urlfield">
        <select :value="methodSel" data-testid="method" aria-label="Metod yoki protokol" :class="'m-' + methodSel" @change="onMethodSel">
          <option v-for="m in ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']" :key="m" :class="'m-' + m">{{ m }}</option>
          <option value="WS" class="m-WS">WS</option><option value="SSE" class="m-SSE">SSE</option>
        </select>
        <div class="urlwrap">
          <UrlEditor ref="urlEl" v-model="d.url" :vars="urlVar" placeholder="https://api.example.com/endpoint/{{id}}  yoki  curl '...' ni bu yerga joylashtiring"
                     @input="onUrlInput" @paste="onUrlPaste" @focus="showHist = true; hist.load()" @blur="hideHist" @enter="isProto ? (plive || protos.connect(tab)) : sendTab(tab)" @tip="chipTip = $event" />
        </div>
      </div>
      <div v-if="showHist && urlHist.length" class="menu" style="position:absolute;left:18px;top:42px;right:150px" data-testid="url-history" role="listbox" aria-label="URL tarixi">
        <button v-for="(h, i) in urlHist" :key="i" role="option" @mousedown.prevent="d.method = h.method; d.url = h.url; d.pathVars = syncPathVars(d.url, d.pathVars); touch()"><b class="m" :class="'m-' + h.method" style="font:700 var(--fs-xs) var(--font-mono);width:52px;text-align:left">{{ h.method }}</b> {{ h.url }}</button>
      </div>
      <span v-if="isProto" class="send-split">
        <button v-if="!plive" class="primary" data-testid="proto-connect" :disabled="!d.url.trim()" @click="protos.connect(tab)"><Icon name="bolt" :size="15" />Ulanish</button>
        <button v-else class="primary stop" data-testid="proto-disconnect" @click="protos.disconnect(tab)"><Icon name="x" :size="15" />Uzish</button>
      </span>
      <span v-else ref="sendSplit" class="send-split" @keydown.esc="sendMenu = false">
        <button v-if="canCancel" class="primary stop" data-testid="send-cancel" @click="cancelSend(tab)"><Icon name="x" :size="15" />Bekor qilish</button>
        <button v-else class="primary" data-testid="send" :disabled="tab.response?.loading" aria-keyshortcuts="Control+Enter Meta+Enter" @click="sendTab(tab)"><Icon name="send" :size="15" />{{ tab.response?.loading ? 'Yuborilmoqda…' : 'Yuborish' }}</button>
        <button class="primary send-caret" data-testid="send-menu" aria-label="Yuborish variantlari" aria-haspopup="menu" :aria-expanded="sendMenu" :disabled="tab.response?.loading" @click="sendMenu = !sendMenu"><Icon name="chevron-down" :size="14" /></button>
        <div v-if="sendMenu" class="menu send-pop" role="menu"><button role="menuitem" data-testid="send-download" @click="sendMenu = false; sendTab(tab, { download: true })">Yuborish va yuklab olish</button></div>
      </span>
    </div>
    <div v-if="chipTip" class="tip-pop" role="tooltip" data-testid="chip-tip" :style="{ left: chipTip.x + 'px', top: chipTip.y + 'px' }">{{ chipTip.text }}</div>
    <div v-if="extraVars.length" class="var-chips" data-testid="var-chips"><span>Boshqa o'zgaruvchilar:</span>
      <span v-for="v in extraVars" :key="v.name" class="var-chip" :class="v.ok ? 'var-ok' : 'var-undef'" data-testid="var-chip" :title="v.title">{{ v.name }}</span>
    </div>
    <div class="work-row">
    <ProtocolPanel v-if="isProto" :tab="tab" />
    <div v-else ref="workEl" class="work" :class="{ side: layout === 'side', maxed: respMax }" data-testid="work">
    <div class="req-pane">
    <div class="sections" data-testid="sections">
      <div class="sec-tabs" role="tablist" aria-label="So'rov bo'limlari" @keydown="onSectionKey">
      <button v-for="s in SECTIONS" :key="s" role="tab" :aria-selected="section === s" :tabindex="section === s ? 0 : -1" :class="{ on: section === s }" :data-section="s" @click="section = s">
        {{ { params: 'Params', headers: 'Headers', auth: 'Auth', body: 'Body', scripts: 'Scripts', settings: 'Sozlamalar', batch: 'Batch / Runner' }[s] }}<span v-if="counts[s]" class="badge">{{ counts[s] }}</span><span v-if="s === 'scripts' && (d.scripts.pre.trim() || d.scripts.test.trim())" class="dot-mark" aria-label="skript bor" data-testid="scripts-dot" />
      </button>
      </div>
      <div style="flex:1" />
      <button data-testid="sections-cookies" class="ghost sm" style="height:26px;margin:0" @click="tabs.open('cookies', 'cookies', 'Cookie\'lar', { permanent: true })">Cookie'lar</button>
    </div>
    <div class="editor" :class="{ fill: fillEditor }" ref="reqEl" @scroll="tab.scroll.req = ($event.target as HTMLElement).scrollTop">
      <template v-if="section === 'params'">
        <KvTable :rows="d.params" quick-attach testid="params-table" @change="onParamsChange" @attach="attachToBody" />
        <div v-if="d.pathVars.length" data-testid="path-vars" style="margin-top:12px">
          <b>Path variables</b>
          <table class="kv"><tbody><tr v-for="pv in d.pathVars" :key="pv.key"><td style="width:160px"><code>:{{ pv.key }}</code></td><td><input v-model="pv.value" placeholder="Qiymat" data-testid="path-var-val" @input="touch"></td></tr></tbody></table>
        </div>
      </template>
      <div v-else-if="section === 'headers'">
        <KvTable :rows="d.headers" testid="headers-table" @change="touch" />
        <div v-if="authRow" class="auth-hint" data-testid="headers-auth-hint">
          <span>Authorization header Auth tabini bosadi<template v-if="authRowParsed"> — uni Auth → {{ authRowParsed.type === 'basic' ? 'Basic Auth' : 'Bearer Token' }} ga ko'chirish qulayroq (papkadan meros, o'zgaruvchilar)</template>.</span>
          <button v-if="authRowParsed" class="sm" data-testid="headers-auth-move" @click="moveAuthHeader">Auth'ga ko'chirish</button>
        </div>
      </div>
      <div v-else-if="section === 'auth'">
        <div v-if="authRow" class="auth-hint" data-testid="auth-header-hint">
          <span v-if="authRowParsed">Headers'da <b>{{ authRowScheme }}</b> token bor<template v-if="authConflict"> va u shu Auth o'rniga yuboriladi</template>.</span>
          <span v-else>Headers'dagi <b>Authorization</b> ({{ authRowScheme }}) yuboriladi<template v-if="authConflict">, bu Auth e'tiborsiz qoldiriladi</template>.</span>
          <button v-if="authRowParsed" class="sm primary" data-testid="auth-header-move" @click="moveAuthHeader">Auth'ga ko'chirish</button>
          <button v-else class="sm" data-testid="auth-header-goto" @click="section = 'headers'">Headers'ga o'tish</button>
        </div>
        <AuthEditor :auth="d.auth" allow-inherit :source="authSrc" :scope-ref="tab.ref" @change="touch" />
      </div>
      <ScriptsPanel v-else-if="section === 'scripts'" :scripts="d.scripts" scope="request" :errors="scriptIssues" :goto="tab.state?.scriptGoto" @change="touch" />
      <div v-else-if="section === 'settings'" data-testid="req-settings">
        <p class="muted">Faqat shu so'rov uchun qayta belgilash; "Sukut" — global sozlama (⚙ Sozlamalar).</p>
        <SettingsForm :model="d.settings" :fallback="wsStore.settings" @change="touch" />
      </div>
      <BatchPanel v-else-if="section === 'batch'" :tab="tab" />
      <div v-else class="body-panel" data-testid="body-panel">
        <div class="body-toolbar">
        <div class="seg-group body-seg" role="radiogroup" aria-label="Body turi" data-testid="body-mode" :data-value="d.body.mode" @keydown.left.prevent="stepMode(-1)" @keydown.right.prevent="stepMode(1)">
          <button v-for="m in BODY_SEGS" :key="m.id" class="seg" :class="{ on: segOn(m.id) }" role="radio" :aria-checked="segOn(m.id)" :tabindex="segOn(m.id) ? 0 : -1" :data-mode="m.id" @click="setMode(m.id)">{{ m.label }}</button>
        </div>
        <select v-if="d.body.mode === 'json' || d.body.mode === 'raw'" :value="fmt" class="body-fmt" aria-label="Body formati" data-testid="body-format" @change="setFormat(($event.target as HTMLSelectElement).value)">
          <option value="json">JSON</option><option value="raw">Text</option><option value="html">HTML</option><option value="javascript">JavaScript</option>
        </select>
        <button v-if="d.body.mode === 'json'" data-testid="beautify" style="margin-left:8px" @click="beautify" title="Cmd/Ctrl+B">Beautify</button>
        <template v-if="ctEditable && ctEditing">
          <input ref="ctInput" v-model="d.body.contentType" class="ct-input" :placeholder="autoCT || 'Content-Type'" aria-label="Content-Type" data-testid="content-type" @input="touch" @keydown.enter.prevent="ctEditing = false" @keydown.esc.prevent="ctEditing = false" @blur="ctEditing = false">
        </template>
        <button v-else-if="effectiveCT && ctEditable" class="ct-text" data-testid="content-type-auto" title="Content-Type'ni o'zgartirish uchun bosing" @click="editCt">Content-Type: {{ effectiveCT }}</button>
        <span v-else-if="effectiveCT" class="ct-text static muted" data-testid="content-type-auto">Content-Type: {{ effectiveCT }}</span>
        </div>
        <CodeEditor v-if="d.body.mode === 'json' || d.body.mode === 'raw'" :key="fmt" v-model="d.body.raw" :lang="fmt === 'json' ? 'json' : fmt === 'html' ? 'html' : fmt === 'javascript' ? 'javascript' : 'raw'" testid="body-raw" label="So'rov tanasi" placeholder='{ "key": "{{value}}" }' class="body-editor" @update:model-value="touch" @beautify="beautify" />
        <div v-else-if="d.body.mode === 'binary'" data-testid="binary-panel" class="bin-zone" :class="{ over: binOver, missing: binMissing }" style="margin-top:8px"
             @dragover.prevent="binOver = true" @dragleave="binOver = false" @drop.prevent="onBinDrop">
          <template v-if="d.body.file.path">
            <Icon name="file" :size="18" />
            <span class="bin-info"><b data-testid="binary-name">{{ d.body.file.name }}</b>
              <span v-if="binMissing" class="fd-miss" data-testid="binary-missing" role="alert">topilmadi, qayta tanlang</span>
              <span v-else class="muted" data-testid="binary-size">{{ binSize }}</span></span>
            <button class="linkbtn" data-testid="binary-replace" @click="binInput?.click()">Almashtirish</button>
            <button class="ghost" aria-label="Faylni olib tashlash" data-testid="binary-clear" @click="d.body.file = { path: '', name: '' }; touch()">×</button>
          </template>
          <template v-else><span class="muted">Faylni shu yerga tashlang yoki</span><button data-testid="binary-pick" @click="binInput?.click()">Fayl tanlash…</button></template>
          <input ref="binInput" type="file" hidden data-testid="binary-file" @change="pickBinary">
        </div>
        <GraphqlPanel v-else-if="d.body.mode === 'graphql'" :tab="tab" />
        <KvTable v-else-if="d.body.mode === 'form'" :rows="d.body.fields" testid="form-table" @change="touch" />
        <KvTable v-else-if="d.body.mode === 'multipart'" :rows="d.body.fields" formdata testid="formdata-table" @change="touch" />
      </div>
    </div>
    </div>
    <div class="resizer-wrap">
    <div class="v-resizer" data-testid="resp-resizer" role="separator" :aria-orientation="layout === 'side' ? 'vertical' : 'horizontal'" :aria-valuenow="Math.round(ratio * 100)" aria-valuemin="0" aria-valuemax="100" aria-label="Javob paneli o'lchami (ikki marta bosish — 50/50)" tabindex="0" @pointerdown="startResize" @dblclick="resetSplit" @keydown.up.prevent="nudge(24)" @keydown.down.prevent="nudge(-24)" @keydown.left.prevent="nudge(24)" @keydown.right.prevent="nudge(-24)" />
      <button class="resize-max" data-testid="resp-maximize" :aria-pressed="respMax" :title="respMax ? 'So\'rov panelini qaytarish' : 'Javobni to\'liq ochish'" :aria-label="respMax ? 'So\'rov panelini qaytarish' : 'Javobni to\'liq ochish'" @pointerdown.stop @dblclick.stop @click="respMax = !respMax"><Icon :name="respMax ? 'chevron-down' : 'chevron-up'" :size="13" /></button>
    </div>
    <section class="resp" ref="respEl" data-testid="response" aria-label="Javob" :style="respStyle" @scroll="tab.scroll.resp = ($event.target as HTMLElement).scrollTop">
      <ResponsePanel :tab="tab" />
    </section>
    </div>
    <aside v-if="docsOpen" class="docs-side" data-testid="docs-side"><DocsPanel v-model="d.description" tid="req-docs" title="Docs" @change="touch" /></aside>
    </div>
  </div>
  <Dialog v-if="curlOpen" title="Kod namunasi" testid="curl-drawer" width="min(960px,92vw)" @close="curlOpen = false">
    <template #actions>
      <select v-model="lang" aria-label="Til" data-testid="snippet-lang"><option v-for="l in LANGS" :key="l[0]" :value="l[0]">{{ l[1] }}</option></select>
      <button data-testid="curl-copy" @click="copyCurl">Nusxa</button>
    </template>
    <CodeEditor :model-value="curlText" :lang="snipLang" readonly :wrap="false" testid="curl-output" label="Kod namunasi" class="code-view" />
  </Dialog>
</template>