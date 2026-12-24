import { mockNuxtImport, mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { receptionPath, useAiReception } from '#module-layers/agenda/frontend/composables/useAiReception'
import ReceptionAnalytics from '#module-layers/agenda/frontend/components/reception/ReceptionAnalytics.vue'
import ReceptionConsent from '#module-layers/agenda/frontend/components/reception/ReceptionConsent.vue'

const { get, put } = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }))
mockNuxtImport('useApi', () => () => ({ get, put }))
mockNuxtImport('useI18n', () => () => ({ t: (key: string) => key, te: () => true, locale: ref('ru') }))

beforeEach(() => {
  get.mockReset()
  put.mockReset()
})

async function loadSettings() {
  const settings = {
    revision: 'version-1', timezone: 'Asia/Dushanbe', configured: { twilio_auth_token: true },
    twilio_account_sid: 'AC' + 'a'.repeat(32), voice_number: '+12345678901'
  }
  get.mockResolvedValueOnce({ data: settings })
  const state = useAiReception()
  await state.load()
  return state
}

describe('AI call settings', () => {
  it('keeps legacy clinics opted out and disarms reminders when either dependency is turned off', async () => {
    const { form, dirty } = await loadSettings()
    expect(dirty.value).toBe(false)
    expect(form.value).toMatchObject({
      enabled: false, voice_enabled: false, outbound_enabled: false, voice_provider: 'twilio',
      outbound_hours_before: 24, outbound_daily_limit: 20, outbound_start_hour: 9, outbound_end_hour: 18
    })
    form.value.enabled = form.value.voice_enabled = true
    expect(form.value.outbound_enabled).toBe(false)
    for (const dependency of ['enabled', 'voice_enabled'] as const) {
      form.value.outbound_enabled = true
      form.value[dependency] = false
      form.value[dependency] = true
      expect(form.value.outbound_enabled).toBe(false)
    }
  })

  it.each([
    { outbound_start_hour: 7 }, { outbound_end_hour: 21 }, { outbound_start_hour: 18 },
    { outbound_daily_limit: 0 }, { outbound_daily_limit: 201 }, { outbound_daily_limit: 1.5 },
    { outbound_hours_before: 0 }, { outbound_hours_before: 73 }
  ])('prevents invalid reminder rules %j', async (invalid) => {
    const { form, problem, save } = await loadSettings()
    Object.assign(form.value, invalid)
    expect(problem.value?.section).toBe('outbound')
    expect(await save()).toBe(false)
    expect(put).not.toHaveBeenCalled()
  })

  it('requires a configured Tajik voice and sends the revision, clearing successful secret replacements', async () => {
    const { form, settings, problem, secrets, save, dirty } = await loadSettings()
    Object.assign(form.value, { enabled: true, voice_enabled: true, voice_language: 'tg-TJ' })
    expect(problem.value?.message).toBe('speechEngine.tajik')
    form.value.voice_provider = 'elevenlabs'
    expect(problem.value?.message).toBe('speechEngine.required')
    form.value.elevenlabs_voice_id = 'short'
    expect(problem.value?.message).toBe('speechEngine.invalidId')
    form.value.elevenlabs_voice_id = 'example-voice'
    secrets.value.elevenlabs_api_key = 'test-replacement'
    expect(problem.value).toBeNull()
    put.mockResolvedValueOnce({
      data: {
        ...settings.value, ...form.value, revision: 'version-2',
        configured: { twilio_auth_token: true, elevenlabs_api_key: true }
      }
    })
    expect(await save()).toBe(true)
    expect(put).toHaveBeenCalledWith(receptionPath + '/settings',
      { ...form.value, revision: 'version-1', elevenlabs_api_key: 'test-replacement' }, { errorToast: false })
    expect(secrets.value).toEqual({})
    expect(settings.value?.revision).toBe('version-2')
    expect(dirty.value).toBe(false)
    expect(problem.value).toBeNull()
  })

  it('does not retry a stale update or silently overwrite a stop from another operator', async () => {
    const { form, save, dirty, settings, saveError } = await loadSettings()
    Object.assign(form.value, { enabled: true, voice_enabled: true, outbound_enabled: true })
    put.mockRejectedValueOnce(new Error('stale'))
    expect(await save()).toBe(false)
    expect(saveError.value).toBe(true)
    expect(dirty.value).toBe(true)
    expect(settings.value?.revision).toBe('version-1')
    expect(put).toHaveBeenCalledTimes(1)
  })
})

const stubs = {
  UButton: { template: '<button><slot /></button>' },
  UCheckbox: { template: '<button @click="$emit(\'update:modelValue\', true)" />' },
  PatientSearch: { template: '<button id="choose" @click="$emit(\'update:modelValue\', { id: \'p1\' })" />' }
}

describe('AI call consent', () => {
  it('requires new explicit consent for a prior opt-out and revokes against the latest phone token', async () => {
    const consent = { patient_id: 'p1', phone_hint: '+•••1234', phone_token: 'a', enabled: false, reason: 'opted_out' }
    get.mockResolvedValueOnce({ data: consent })
    put.mockResolvedValueOnce({ data: { ...consent, enabled: true, phone_token: 'b' } })
    put.mockResolvedValueOnce({ data: consent })
    const wrapper = await mountSuspended(ReceptionConsent, { global: { stubs } })
    await wrapper.get('#choose').trigger('click')
    await flushPromises()
    const save = '[data-testid="save-consent"]'
    expect(wrapper.get(save).attributes()).toHaveProperty('disabled')
    expect(put).not.toHaveBeenCalled()
    await wrapper.get('[data-testid="approve-consent"]').trigger('click')
    await wrapper.get(save).trigger('click')
    await flushPromises()
    const endpoint = receptionPath + '/outbound/consents/p1'
    expect(put).toHaveBeenCalledWith(endpoint, { enabled: true, phone_token: 'a' }, expect.anything())
    await wrapper.get(save).trigger('click')
    await flushPromises()
    expect(put).toHaveBeenCalledWith(endpoint, { enabled: false, phone_token: 'b' }, expect.anything())
    expect(wrapper.get(save).attributes()).toHaveProperty('disabled')
    wrapper.unmount()
  })
})

function report(total: number) {
  return {
    data: {
      timezone: 'Asia/Dushanbe', daily: [],
      inbound: { total, booked: 4, booking_rate: 40, avg_turns: 2, handoff: 1, closed: 4, active: 1 },
      outbound: {
        total: total * 2, confirmed: 10, confirmation_rate: 50, avg_duration_seconds: null, answered: 10,
        declined: 0, handoff: 0, opted_out: 0, no_response: 10, failed: 0, pending: 0, stale: 0,
        by_language: { 'tg-TJ': 5 }
      }
    }
  }
}

describe('AI call analytics', () => {
  it('separates directions, handles missing duration and ignores a late report after a period change', async () => {
    get.mockResolvedValueOnce(report(10))
    let resolveLater!: (result: ReturnType<typeof report>) => void
    get.mockReturnValueOnce(new Promise((resolve) => {
      resolveLater = resolve
    }))
    get.mockResolvedValueOnce(report(45))
    const wrapper = await mountSuspended(ReceptionAnalytics, { global: { stubs } })
    await flushPromises()
    const total = '[data-testid="report-metric-total"]'
    expect(wrapper.get(total).text()).toBe('10')
    await wrapper.get('[data-testid="report-outbound"]').trigger('click')
    expect(wrapper.get(total).text()).toBe('20')
    expect(wrapper.text()).toContain('Тоҷикӣ')
    expect(wrapper.get('[data-testid="report-metric-avg_duration"]').text()).toBe('—')
    await wrapper.get('[data-testid="report-30"]').trigger('click')
    await wrapper.get('[data-testid="report-90"]').trigger('click')
    await flushPromises()
    resolveLater(report(25))
    await flushPromises()
    expect(get).toHaveBeenLastCalledWith(receptionPath + '/analytics', expect.objectContaining({ query: { days: 90 } }))
    expect(wrapper.get(total).text()).toBe('90')
    wrapper.unmount()
  })
})
