<script setup lang="ts">
import { computed, ref } from 'vue'
import { defaultCfg, type AuthDraft } from '../lib/auth'
import { clearToken, getNewToken, isCodeFlow, isExpired, tokenFor } from '../lib/oauth'
import { flatVars, type AuthSource } from '../lib/scope'
import { authName, openNodeTab } from '../lib/nodes'
import { showToast } from '../lib/ui'
import { decodeBasic } from '../lib/authheader'

const props = defineProps<{ auth: AuthDraft; allowInherit?: boolean; inheritNote?: string; scopeRef?: string | null; source?: AuthSource | null }>()
const emit = defineEmits<{ change: [] }>()
const showPass = ref(false)
const touch = () => emit('change')
const preview = computed(() => (props.auth.user || props.auth.pass ? '••••' : ''))
// Tayyor "Basic xxx" tokenini joylashtirish → login/parol
const pasteOpen = ref(false), pasteVal = ref(''), pasteErr = ref('')
function applyPaste() {
  const v = pasteVal.value.trim()
  if (!v) return
  const b = decodeBasic(v)
  if (!b) { pasteErr.value = "Token tanilmadi: \"Basic <base64>\" yoki faqat base64 kutiladi, ichida login:parol bo'lishi kerak"; return }
  props.auth.user = b.user; props.auth.pass = b.pass
  pasteVal.value = ''; pasteErr.value = ''; pasteOpen.value = false
  touch(); showToast("Token login va parolga ajratildi", 'success')
}
const onPaste = () => setTimeout(applyPaste, 0)
function onType() {
  const d = defaultCfg(props.auth.type)
  props.auth.cfg = { ...d, ...props.auth.cfg, ...(d.algorithm ? { algorithm: d.algorithm } : {}) }       // `algorithm` turlar orasida ma'nosi har xil (JWT HS256 / Hawk sha256)
  touch()
}

interface Field { k: string; label: string; secret?: boolean; options?: [string, string][]; area?: boolean; show?: (c: Record<string, string>) => boolean; ph?: string }
const OAUTH_GRANTS: [string, string][] = [['client_credentials', 'Client Credentials'], ['password', 'Password Credentials'], ['authorization_code', 'Authorization Code'], ['authorization_code_pkce', 'Authorization Code (PKCE)'], ['implicit', 'Implicit']]
const FIELDS: Record<string, Field[]> = {
  apikey: [{ k: 'key', label: 'Key' }, { k: 'value', label: 'Value' }, { k: 'in', label: 'Qo\'shish', options: [['header', 'Header'], ['query', 'Query params']] }],
  digest: [{ k: 'username', label: 'Username' }, { k: 'password', label: 'Password', secret: true }],
  awsv4: [{ k: 'accessKey', label: 'AccessKey' }, { k: 'secretKey', label: 'SecretKey', secret: true }, { k: 'region', label: 'Region' }, { k: 'service', label: 'Service' }, { k: 'sessionToken', label: 'Session token', secret: true }],
  hawk: [{ k: 'authId', label: 'Hawk Auth ID' }, { k: 'authKey', label: 'Hawk Auth Key', secret: true }, { k: 'algorithm', label: 'Algoritm', options: [['sha256', 'SHA-256'], ['sha1', 'SHA-1']] },
         { k: 'extraData', label: 'Ext (ixtiyoriy)' }, { k: 'appId', label: 'App ID (ixtiyoriy)' }, { k: 'delegation', label: 'Delegation (ixtiyoriy)', show: c => !!c.appId },
         { k: 'includePayloadHash', label: 'Payload hash', options: [['false', "Yo'q"], ['true', 'Ha (body SHA)']] }],
  ntlm: [{ k: 'username', label: 'Username' }, { k: 'password', label: 'Password', secret: true }, { k: 'domain', label: 'Domain (ixtiyoriy)' }, { k: 'workstation', label: 'Workstation (ixtiyoriy)' }],
  jwt: [{ k: 'algorithm', label: 'Algoritm', options: [...['HS', 'RS', 'PS', 'ES'].flatMap(f => ['256', '384', '512'].map(n => [f + n, f + n] as [string, string]))] },
        { k: 'secret', label: 'Secret', secret: true, show: c => (c.algorithm ?? 'HS256').startsWith('HS') },
        { k: 'privateKey', label: 'Private key (PEM)', area: true, ph: '-----BEGIN PRIVATE KEY-----', show: c => !(c.algorithm ?? 'HS256').startsWith('HS') },
        { k: 'passphrase', label: 'Passphrase (ixtiyoriy)', secret: true, show: c => !(c.algorithm ?? 'HS256').startsWith('HS') },
        { k: 'payload', label: 'Payload (JSON)', area: true }, { k: 'addTo', label: 'Qo\'shish', options: [['header', 'Header'], ['query', 'Query params']] },
        { k: 'headerPrefix', label: 'Header prefiksi', show: c => c.addTo !== 'query' }, { k: 'queryParamKey', label: 'Query kaliti', ph: 'token', show: c => c.addTo === 'query' }],
  oauth2: [
    { k: 'grant_type', label: 'Grant turi', options: OAUTH_GRANTS },
    { k: 'authUrl', label: 'Auth URL', show: c => isCodeFlow(c.grant_type) },
    { k: 'accessTokenUrl', label: 'Access Token URL', show: c => c.grant_type !== 'implicit' },
    { k: 'clientId', label: 'Client ID' },
    { k: 'clientSecret', label: 'Client Secret', secret: true, show: c => c.grant_type !== 'implicit' && c.grant_type !== 'authorization_code_pkce' },
    { k: 'scope', label: 'Scope' },
    { k: 'username', label: 'Username', show: c => c.grant_type === 'password' },
    { k: 'password', label: 'Password', secret: true, show: c => c.grant_type === 'password' },
    { k: 'redirect_uri', label: 'Redirect URI', ph: 'sukut: /oauth/callback', show: c => isCodeFlow(c.grant_type) },
    { k: 'client_authentication', label: 'Client autentifikatsiyasi', options: [['header', 'Basic Auth header'], ['body', 'Body\'da'] ], show: c => c.grant_type !== 'implicit' },
    { k: 'addTokenTo', label: 'Tokenni qo\'shish', options: [['header', 'Header'], ['queryParams', 'Query params']] },
    { k: 'headerPrefix', label: 'Header prefiksi', show: c => c.addTokenTo !== 'queryParams' },
  ],
}
const fields = computed(() => (FIELDS[props.auth.type] ?? []).filter(f => !f.show || f.show(props.auth.cfg)))

const busy = ref(false), oerr = ref('')
const tok = computed(() => (props.auth.type === 'oauth2' ? tokenFor(props.auth) : null))
const tokenInfo = computed(() => {
  const t = tok.value
  if (!t) return ''
  if (!t.expires_at) return 'muddati ko\'rsatilmagan'
  return isExpired(t, 0) ? 'muddati tugagan' : `${Math.max(0, t.expires_at - Math.floor(Date.now() / 1000))} s qoldi`
})
async function getToken() {
  busy.value = true; oerr.value = ''
  try { await getNewToken(props.auth, flatVars(props.scopeRef ?? null)); showToast('Token olindi', 'success') }
  catch (e: any) { oerr.value = e.message }
  finally { busy.value = false }
}
const copyTok = () => { navigator.clipboard?.writeText(tok.value?.access_token ?? ''); showToast('Nusxalandi', 'success') }
</script>

<template>
  <div data-testid="auth-panel">
    <select v-model="auth.type" data-testid="auth-type" aria-label="Auth turi" @change="onType">
      <option v-if="allowInherit" value="inherit">Meros (Inherit)</option>
      <option value="none">Auth yo'q</option><option value="bearer">Bearer Token</option><option value="basic">Basic Auth</option><option value="custom">Custom</option>
      <option value="apikey">API Key</option><option value="digest">Digest Auth</option><option value="oauth2">OAuth 2.0</option><option value="awsv4">AWS Signature V4</option><option value="jwt">JWT Bearer</option><option value="hawk">Hawk</option><option value="ntlm">NTLM</option>
    </select>
    <div v-if="auth.type === 'inherit'" class="inherit-box" data-testid="auth-inherit-box">
      <template v-if="source">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap"><span class="badge" style="background:var(--accent-weak);color:var(--accent-text)" data-testid="auth-inherit-type">{{ authName(source.pm) }}</span>
          <span data-testid="auth-inherit-src"><b>«{{ source.name }}»</b> {{ source.scope === 'folder' ? 'papkasidan' : "collection'dan" }}</span>
          <button class="sm" data-testid="auth-inherit-link" @click="openNodeTab(source.cid, source.scope === 'folder' ? source.id : null, 'auth')">{{ source.scope === 'folder' ? "Papkaga o'tish" : "Collection'ga o'tish" }}</button></div>
        <p class="muted" style="margin:6px 0 0;font-size:var(--fs-sm)" data-testid="auth-inherit-note">{{ inheritNote || `Meros: ${source.type} — «${source.name}» ${source.scope === 'folder' ? 'papkasi' : 'collection'} auth'i ishlatiladi.` }}</p>
      </template>
      <p v-else class="muted" style="margin:0" data-testid="auth-inherit-note">{{ inheritNote || "Meros: ota papka va collection'da auth yo'q — Auth yuborilmaydi." }}</p>
    </div>
    <p v-if="auth.type === 'bearer'"><input v-var-complete v-model="auth.token" placeholder="Token" style="width:100%" data-testid="auth-token" @input="touch"></p>
    <template v-if="auth.type === 'basic'">
      <p><input v-var-complete v-model="auth.user" placeholder="Username" aria-label="Username" data-testid="auth-user" @input="touch"> <input v-var-complete v-model="auth.pass" :type="showPass ? 'text' : 'password'" placeholder="Password" aria-label="Password" data-testid="auth-pass" @input="touch"> <button class="ghost" data-testid="auth-eye" :aria-label="showPass ? 'Parolni yashirish' : 'Parolni ko\'rsatish'" @click="showPass = !showPass">👁</button> <span class="muted" data-testid="auth-preview">Authorization: Basic {{ preview }}</span></p>
      <button v-if="!pasteOpen" class="ghost sm" data-testid="auth-paste-open" @click="pasteOpen = true">Tayyor tokenni joylashtirish (Basic …)</button>
      <div v-else class="auth-paste" data-testid="auth-paste">
        <input v-model="pasteVal" type="password" placeholder="Basic c3lz… yoki faqat base64" aria-label="Basic token" data-testid="auth-paste-input" autofocus @keydown.enter.prevent="applyPaste" @paste="onPaste">
        <button class="sm primary" data-testid="auth-paste-apply" @click="applyPaste">Ajratish</button>
        <button class="sm ghost" @click="pasteOpen = false; pasteErr = ''; pasteVal = ''">Bekor</button>
        <p v-if="pasteErr" class="err" style="width:100%;margin:0" data-testid="auth-paste-err">{{ pasteErr }}</p>
      </div>
    </template>
    <p v-if="auth.type === 'custom'"><input v-var-complete v-model="auth.custom" placeholder="Authorization qiymati" style="width:100%" data-testid="auth-custom" @input="touch"></p>

    <table v-if="fields.length" class="kv auth-fields" data-testid="auth-fields"><tbody>
      <tr v-for="f in fields" :key="f.k">
        <td style="width:190px" class="muted">{{ f.label }}</td>
        <td>
          <select v-if="f.options" v-model="auth.cfg[f.k]" :data-testid="'auth-f-' + f.k" :aria-label="f.label" @change="touch"><option v-for="o in f.options" :key="o[0]" :value="o[0]">{{ o[1] }}</option></select>
          <textarea v-else-if="f.area" v-var-complete v-model="auth.cfg[f.k]" :placeholder="f.ph" spellcheck="false" :aria-label="f.label" :data-testid="'auth-f-' + f.k" style="width:100%;min-height:90px;height:auto;font-family:ui-monospace,monospace" @input="touch" />
          <input v-else v-var-complete v-model="auth.cfg[f.k]" :type="f.secret ? 'password' : 'text'" :aria-label="f.label" :placeholder="f.ph" :data-testid="'auth-f-' + f.k" style="width:100%" @input="touch">
        </td>
      </tr>
    </tbody></table>

    <div v-if="auth.type === 'oauth2'" style="margin-top:10px" data-testid="oauth-box">
      <button class="primary" data-testid="oauth-get" :disabled="busy" @click="getToken">{{ busy ? 'Kutilmoqda…' : 'Get New Access Token' }}</button>
      <button v-if="tok" class="ghost" data-testid="oauth-clear" @click="clearToken(auth); touch()">Tokenni o'chirish</button>
      <p v-if="oerr" class="err" data-testid="oauth-error">{{ oerr }}</p>
      <div v-if="tok" data-testid="oauth-token" style="margin-top:8px">
        <span class="muted">Joriy token:</span> <code data-testid="oauth-token-value">{{ tok.access_token.slice(0, 6) }}••••••</code>
        <button class="ghost" data-testid="oauth-copy" @click="copyTok">Nusxa</button>
        <span class="muted" data-testid="oauth-expiry">· {{ tokenInfo }}</span>
        <span v-if="tok.refresh_token" class="muted"> · refresh bor</span>
      </div>
      <p v-else class="muted" data-testid="oauth-none">Token yo'q. Yuborishda to'g'ridan-to'g'ri grantlar (Client Credentials/Password) tokenni o'zi oladi va yangilaydi.</p>
    </div>
  </div>
</template>
