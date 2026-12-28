<script setup lang="ts">
/** AI yordamchi: javobdan testlar yozish yoki xatoni tushuntirish. Taklif qilingan kod o'zi ishga tushmaydi va saqlanmaydi. */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import Dialog from './Dialog.vue'
import { appendTests, askAi, integrations, type AiAnswer, type AiKind } from '../lib/integrations'
import { renderMarkdown } from '../lib/markdown'
import { showToast } from '../lib/ui'
import { useTabs, type Tab } from '../stores/tabs'

const props = defineProps<{ tab: Tab }>()
const emit = defineEmits<{ close: [] }>()
const kind = ref<AiKind>('explain'), loading = ref(false), err = ref(''), ans = ref<AiAnswer | null>(null), secs = ref(0)
let run = 0, timer: ReturnType<typeof setInterval> | undefined
const html = computed(() => renderMarkdown(ans.value?.text ?? ''))
async function ask(k: AiKind) {
  const me = ++run
  kind.value = k; loading.value = true; err.value = ''; ans.value = null; secs.value = 0
  clearInterval(timer); timer = setInterval(() => secs.value++, 1000)
  try { const r = await askAi(props.tab, k); if (me === run) ans.value = r } catch (e: any) { if (me === run) err.value = e.message || 'AI javob bermadi' }
  if (me === run) { loading.value = false; clearInterval(timer) }
}
function insert() {
  const d = props.tab.draft!
  d.scripts.test = appendTests(d.scripts.test, ans.value!.code!)
  useTabs().touch(props.tab.id)
  props.tab.activeSection = 'scripts'
  props.tab.state ??= {}
  props.tab.state.scriptGoto = { kind: 'test', line: d.scripts.test.split('\n').length - ans.value!.code!.trim().split('\n').length, nonce: Date.now() }
  showToast("Testlar skript oxiriga qo'shildi. Ko'rib chiqing va so'rovni qayta yuboring", 'success', 5000)
  emit('close')
}
const copy = () => { navigator.clipboard?.writeText(ans.value?.code ?? ans.value?.text ?? ''); showToast('Nusxalandi', 'success') }
const failing = props.tab.response?.scripts?.tests?.some((t: any) => !t.passed) || !(Number(props.tab.response?.status) < 400)
onMounted(() => ask(failing ? 'explain' : 'tests'))
onBeforeUnmount(() => { run++; clearInterval(timer) })
</script>

<template>
  <Dialog title="AI yordamchi" testid="ai-dialog" width="min(760px,94vw)" @close="emit('close')">
    <div class="ai-top">
      <div class="seg-group" role="group" aria-label="AI vazifasi">
        <button class="seg" :class="{ on: kind === 'tests' }" :aria-pressed="kind === 'tests'" data-testid="ai-kind-tests" @click="ask('tests')">Test yozish</button>
        <button class="seg" :class="{ on: kind === 'explain' }" :aria-pressed="kind === 'explain'" data-testid="ai-kind-explain" @click="ask('explain')">Javobni tushuntirish</button>
      </div>
      <span class="muted ai-model" data-testid="ai-model-name">{{ integrations.ai.model }}{{ integrations.ai.external ? ' · tashqi server' : '' }}</span>
    </div>
    <div class="ai-out" aria-live="polite">
      <div v-if="loading" class="state-loading ai-wait" role="status" data-testid="ai-loading"><span class="spinner" aria-hidden="true" /> Model o'ylayapti… {{ secs }} s</div>
      <p v-else-if="err" class="state-error int-msg" role="alert" data-testid="ai-error">{{ err }}</p>
      <template v-else-if="kind === 'tests' && ans?.code">
        <p v-if="ans.problem" class="state-error int-msg" role="alert" data-testid="ai-problem">{{ ans.problem }}</p>
        <pre class="ai-code" tabindex="0" role="region" aria-label="Taklif qilingan testlar" data-testid="ai-code">{{ ans.code }}</pre>
      </template>
      <div v-else-if="ans?.text" class="md" data-testid="ai-text" v-html="html" />
      <p v-if="ans?.truncated" class="muted int-msg">Javob uzunlik chegarasida kesilgan.</p>
    </div>
    <p class="muted ai-note">AI xato qilishi mumkin: natijani tekshirib ishlating. Tokenlar va maxfiy qiymatlar modelga yashirilgan holda yuborildi.</p>
    <template #footer>
      <button @click="emit('close')">Yopish</button>
      <button data-testid="ai-retry" :disabled="loading" @click="ask(kind)">Qayta so'rash</button>
      <button v-if="ans" data-testid="ai-copy" @click="copy">Nusxa</button>
      <button v-if="kind === 'tests'" class="primary" data-testid="ai-insert" :disabled="!ans?.code || !!ans.problem" @click="insert">Tests'ga qo'shish</button>
    </template>
  </Dialog>
</template>
