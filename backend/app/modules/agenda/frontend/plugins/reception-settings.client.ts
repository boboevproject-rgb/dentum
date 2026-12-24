import { registerSettingsPage } from '~~/app/composables/useSettingsRegistry'
import { PERMISSIONS } from '~~/app/config/permissions'

export default defineNuxtPlugin(() => {
  registerSettingsPage({
    path: 'ai-reception',
    category: 'integrations',
    to: '/settings/ai-reception',
    labelKey: 'aiReception.title',
    descriptionKey: 'aiReception.description',
    permission: PERMISSIONS.admin.clinicWrite,
    icon: 'i-lucide-bot-message-square',
    searchKeywords: ['whatsapp', 'instagram', 'twilio', 'openai', 'elevenlabs', 'calls', 'ai', 'phone', 'call center', 'звонки', 'ии', 'регистратура', 'запись', 'обзвон', 'колл-центр', 'таджикский', 'тоҷикӣ', 'аналитика'],
    order: 10
  })
})
