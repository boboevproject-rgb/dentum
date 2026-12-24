<script setup lang="ts">
import { fr, es, en, pt, pt_br, de, hu, pl, it, ar, ru } from '@nuxt/ui/locale'

const { t, locale } = useI18n()

// @nuxt/ui does not ship Tamil or Telugu locales yet; fall back to English for
// built-in UI labels while vue-i18n still serves the app's ta/te messages.
const nuxtUILocales: Record<string, typeof en> = { en, fr, es, pt, 'pt-BR': pt_br, de, hu, pl, it, ar, ru, 'ta': en, 'te': en, 'hi': en }
const nuxtUILocale = computed(() => nuxtUILocales[locale.value] || en)

// Direction comes from the Nuxt UI locale entry (ar has dir: 'rtl').
const htmlDir = computed(() => nuxtUILocale.value.dir ?? 'ltr')

useHead(() => ({
  meta: [
    { name: 'viewport', content: 'width=device-width, initial-scale=1' }
  ],
  htmlAttrs: {
    lang: locale.value,
    dir: htmlDir.value
  }
}))

useSeoMeta({
  title: 'Dentum',
  // Private workspaces and single-use patient links are never search results.
  // Only the public product page opts in to indexing.
  robots: 'noindex, nofollow',
  description: t('app.tagline')
})
</script>

<template>
  <UApp
    :locale="nuxtUILocale"
    :toaster="{ label: t('app.toastLabel') }"
  >
    <NuxtLayout>
      <NuxtPage />
    </NuxtLayout>
  </UApp>
</template>
