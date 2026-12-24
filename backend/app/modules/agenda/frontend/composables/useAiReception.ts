import type { ApiResponse } from '~~/app/types'

export const receptionPath = '/api/v1/agenda/reception'

export const channels = ['whatsapp', 'instagram', 'voice'] as const
export type Channel = typeof channels[number]
export const channelIcons: Record<Channel, string> = {
  whatsapp: 'i-lucide-message-circle',
  instagram: 'i-lucide-instagram',
  voice: 'i-lucide-phone-call'
}

export const channelSecrets = {
  whatsapp: ['wa_token', 'wa_app_secret', 'wa_verify_token'],
  instagram: ['ig_token', 'ig_app_secret', 'ig_verify_token'],
  voice: ['twilio_auth_token']
} as const
export type SecretKey = typeof channelSecrets[Channel][number] | 'openai_api_key' | 'elevenlabs_api_key'
export type Secrets = Partial<Record<SecretKey, string>>

function emptyForm() {
  return {
    enabled: false,
    whatsapp_enabled: false,
    instagram_enabled: false,
    voice_enabled: false,
    outbound_enabled: false,
    outbound_hours_before: 24,
    outbound_start_hour: 9,
    outbound_end_hour: 18,
    outbound_daily_limit: 20,
    booking_enabled: false,
    llm_enabled: false,
    transcribe_enabled: false,
    greeting: '',
    clinic_info: '',
    professional_id: null as string | null,
    cabinet_id: null as string | null,
    slot_minutes: 30,
    horizon_days: 7,
    openai_model: '',
    wa_phone_id: '',
    ig_account_id: '',
    meta_version: 'v24.0',
    twilio_account_sid: '',
    voice_number: '',
    handoff_number: '',
    voice_language: 'ru-RU' as 'ru-RU' | 'en-US' | 'tg-TJ',
    voice_provider: 'twilio' as 'twilio' | 'elevenlabs',
    elevenlabs_voice_id: ''
  }
}

export type ReceptionForm = ReturnType<typeof emptyForm>
interface Choice { id: string, name: string }
export interface ReceptionSettings extends ReceptionForm {
  revision?: string | null
  timezone: string
  configured: Partial<Record<SecretKey, boolean>>
  callback_urls: Partial<Record<Channel, string>>
  professionals: Choice[]
  cabinets: Choice[]
  schedules_active: boolean
}

export interface Handoff {
  id: string
  channel: Channel
  sender: string
  reason: string
  text: string
  created_at: string
}

export interface PreviewReply {
  status: 'active' | 'booked' | 'closed' | 'handoff'
  session_id: string
  text: string
}

// Keep only writable fields. In particular, replacement tokens never come
// from the GET response or persist in Nuxt's SSR state.
function editable(saved: ReceptionSettings): ReceptionForm {
  return Object.fromEntries(Object.entries(emptyForm())
    .map(([key, fallback]) => [key, saved[key as keyof ReceptionForm] ?? fallback])) as ReceptionForm
}

interface Problem {
  section: 'assistant' | 'channels' | 'outbound'
  message: string
  channel?: Channel
}

export function useAiReception() {
  const api = useApi()
  const settings = shallowRef<ReceptionSettings | null>(null)
  const form = ref(emptyForm())
  const secrets = ref<Secrets>({})
  const saving = ref(false)
  const loading = ref(true)
  const saveError = ref(false)
  // Pausing a dependency disarms calls. Re-enabling the channel must never
  // silently resume a previously scheduled campaign.
  watch(() => form.value.enabled && form.value.voice_enabled, (enabled) => {
    if (!enabled) form.value.outbound_enabled = false
  }, { flush: 'sync' })
  const dirty = computed(() => !!settings.value && (
    Object.values(secrets.value).some(v => v !== undefined)
    || JSON.stringify(editable(settings.value)) !== JSON.stringify(form.value)
  ))

  function reset() {
    if (settings.value) form.value = editable(settings.value)
    secrets.value = {}
    saveError.value = false
  }

  async function load() {
    loading.value = true
    try {
      settings.value = (await api.get<ApiResponse<ReceptionSettings>>(receptionPath + '/settings')).data
      reset()
    } catch {
      settings.value = null
    } finally {
      loading.value = false
    }
  }

  function hasSecret(key: SecretKey) {
    const replacement = secrets.value[key]
    return replacement === undefined ? !!settings.value?.configured[key] : !!replacement.trim()
  }

  const problem = computed<Problem | null>(() => {
    const draft = form.value
    const s = settings.value
    if (!s) return null
    if (draft.llm_enabled && (!hasSecret('openai_api_key') || !draft.openai_model.trim())) {
      return { section: 'assistant', message: 'aiRequired' }
    }
    if (draft.transcribe_enabled && !hasSecret('openai_api_key')) {
      return { section: 'assistant', message: 'transcriptionKeyRequired' }
    }
    if (!/^[a-zA-Z0-9_.:-]{0,90}$/.test(draft.openai_model)) {
      return { section: 'assistant', message: 'modelInvalid' }
    }
    if (!Number.isInteger(draft.horizon_days) || draft.horizon_days < 1 || draft.horizon_days > 30) {
      return { section: 'assistant', message: 'daysRequired' }
    }
    if (draft.enabled && draft.booking_enabled) {
      if (!s.schedules_active) return { section: 'assistant', message: 'scheduleRequired' }
      if (!s.professionals.some(p => p.id === draft.professional_id)) {
        return { section: 'assistant', message: 'doctorRequired' }
      }
      if (!s.cabinets.length || (draft.cabinet_id && !s.cabinets.some(c => c.id === draft.cabinet_id))) {
        return { section: 'assistant', message: 'cabinetRequired' }
      }
    }
    const numeric = /^\d{0,32}$/
    if (!numeric.test(draft.wa_phone_id) || !numeric.test(draft.ig_account_id)) {
      return { section: 'channels', channel: numeric.test(draft.wa_phone_id) ? 'instagram' : 'whatsapp', message: 'idInvalid' }
    }
    if (!/^v\d{1,3}\.0$/.test(draft.meta_version)) {
      return { section: 'channels', channel: 'whatsapp', message: 'versionInvalid' }
    }
    if (!Number.isInteger(draft.outbound_hours_before) || draft.outbound_hours_before < 1 || draft.outbound_hours_before > 72) {
      return { section: 'outbound', message: 'outbound.invalidHours' }
    }
    if (!Number.isInteger(draft.outbound_daily_limit) || draft.outbound_daily_limit < 1 || draft.outbound_daily_limit > 200) {
      return { section: 'outbound', message: 'outbound.invalidLimit' }
    }
    if (!Number.isInteger(draft.outbound_start_hour) || !Number.isInteger(draft.outbound_end_hour)
      || draft.outbound_start_hour < 8 || draft.outbound_end_hour > 20 || draft.outbound_start_hour >= draft.outbound_end_hour) {
      return { section: 'outbound', message: 'outbound.invalidWindow' }
    }
    if (draft.elevenlabs_voice_id && !/^[a-zA-Z0-9_-]{8,64}$/.test(draft.elevenlabs_voice_id)) {
      return { section: 'channels', channel: 'voice', message: 'speechEngine.invalidId' }
    }
    if (!draft.enabled) return null
    for (const channel of channels) {
      if (!draft[`${channel}_enabled`]) continue
      const missing = channel === 'voice'
        ? !draft.twilio_account_sid.trim() || !draft.voice_number.trim()
        : !(channel === 'whatsapp' ? draft.wa_phone_id : draft.ig_account_id).trim() || !draft.meta_version.trim()
      if (missing || channelSecrets[channel].some(k => !hasSecret(k))) {
        return { section: 'channels', channel, message: 'credentialsRequired' }
      }
      if (channel === 'voice') {
        if (!/^AC[a-fA-F0-9]{32}$/.test(draft.twilio_account_sid)) {
          return { section: 'channels', channel, message: 'sidInvalid' }
        }
        const phone = /^\+[1-9]\d{6,14}$/
        if (!phone.test(draft.voice_number) || (draft.handoff_number && !phone.test(draft.handoff_number))) {
          return { section: 'channels', channel, message: 'phoneRequired' }
        }
        if (draft.voice_number === draft.handoff_number) {
          return { section: 'channels', channel, message: 'differentNumbers' }
        }
        if (draft.voice_language === 'tg-TJ' && draft.voice_provider !== 'elevenlabs') {
          return { section: 'channels', channel, message: 'speechEngine.tajik' }
        }
        if (draft.voice_provider === 'elevenlabs' && (!hasSecret('elevenlabs_api_key') || !draft.elevenlabs_voice_id)) {
          return { section: 'channels', channel, message: 'speechEngine.required' }
        }
      }
    }
    return null
  })

  async function save(): Promise<boolean> {
    if (saving.value || !settings.value || problem.value) return false
    saving.value = true
    saveError.value = false
    try {
      const response = await api.put<ApiResponse<ReceptionSettings>>(
        receptionPath + '/settings', { ...form.value, ...secrets.value, revision: settings.value.revision }, { errorToast: false }
      )
      settings.value = response.data
      reset()
      return true
    } catch {
      // Validation details can contain submitted secrets. Never render them.
      saveError.value = true
      return false
    } finally {
      saving.value = false
    }
  }

  return { settings, form, secrets, saving, loading, dirty, saveError, problem, reset, load, save }
}
