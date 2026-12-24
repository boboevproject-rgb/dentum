<script setup lang="ts">
defineProps<{ login?: boolean }>()
const { currentLocale, changeLocale } = useLocale()
const { fullManualUrl } = useHelp()
const ru = computed(() => currentLocale.value.startsWith('ru'))
</script>

<template>
  <header class="public-header">
    <div class="public-width bar">
      <NuxtLink
        class="brand"
        to="/"
      >
        <img
          src="/logo-icon.svg"
          alt=""
          width="38"
          height="38"
        >
        Dentum
      </NuxtLink>
      <nav v-if="!login">
        <a href="#features">
          <span class="full">{{ ru ? 'Возможности' : 'Features' }}</span>
          <span class="compact">{{ ru ? 'Функции' : 'Features' }}</span>
        </a>
        <a href="#treatment">
          <span class="full">{{ ru ? 'План лечения' : 'Treatment planning' }}</span>
          <span class="compact">{{ ru ? 'Планы' : 'Plans' }}</span>
        </a>
        <a href="#workflow">
          <span class="full">{{ ru ? 'Для команды' : 'For the team' }}</span>
          <span class="compact">{{ ru ? 'Команда' : 'Team' }}</span>
        </a>
        <a href="#questions">{{ ru ? 'Вопросы' : 'FAQ' }}</a>
        <a
          v-if="fullManualUrl"
          class="full"
          :href="fullManualUrl"
          target="_blank"
          rel="noopener noreferrer"
        >
          {{ ru ? 'Руководство (EN)' : 'Manual' }}
          <UIcon name="i-lucide-arrow-up-right" />
        </a>
      </nav>
      <div class="actions">
        <button
          v-if="login"
          type="button"
          :aria-label="ru ? 'Switch to English' : 'Переключить на русский'"
          @click="changeLocale(ru ? 'en' : 'ru')"
        >
          <UIcon name="i-lucide-globe" />
          {{ ru ? 'EN' : 'RU' }}
        </button>
        <NuxtLink
          v-else
          class="language"
          :to="ru ? '/en' : '/ru'"
          :hreflang="ru ? 'en' : 'ru'"
          :aria-label="ru ? 'Switch to English' : 'Переключить на русский'"
        >
          <UIcon name="i-lucide-globe" />
          {{ ru ? 'EN' : 'RU' }}
        </NuxtLink>
        <NuxtLink
          v-if="login"
          class="back"
          to="/"
        >
          <UIcon name="i-lucide-arrow-left" />
          {{ ru ? 'На главную' : 'Home' }}
        </NuxtLink>
        <NuxtLink
          v-else
          class="enter"
          to="/login"
        >
          {{ ru ? 'Войти' : 'Sign in' }}
          <UIcon name="i-lucide-arrow-right" />
        </NuxtLink>
      </div>
    </div>
  </header>
</template>

<style scoped>
.public-header { background: var(--paper); border-bottom: 1px solid var(--line); }
.bar, .actions, nav, a, button {
  display: flex;
  align-items: center;
  gap: .5rem;
}
.bar { justify-content: space-between; min-height: 5rem; }
.brand { gap: .7rem; font-size: 1.55rem; color: var(--ink); font-weight: 730; letter-spacing: -.055em; }
nav { gap: clamp(.95rem, 2.2vw, 2.25rem); }
.compact { display: none; }
button, a { min-height: 44px; color: var(--sub); font-size: .93rem; font-weight: 540; }
button, .language { padding-inline: .65rem; font-weight: 620; font-size: .85rem; }
.actions { gap: 1.4rem; }
.enter, .back { color: var(--ink); font-weight: 620; }
.enter { gap: .9rem; padding-inline: 1.25rem; border-radius: 12px; border: 1px solid var(--line); }
.actions .iconify { font-size: 1.1rem; }
.enter:hover { border-color: currentColor; }
@media (max-width: 1090px) {
  .bar { flex-wrap: wrap; padding-block: .7rem; gap: .3rem; }
  nav { order: 3; width: 100%; overflow-x: auto; justify-content: safe center; gap: 1.35rem; }
  nav a { font-size: .86rem; white-space: nowrap; }
  nav a:focus-visible { outline-offset: -3px; }
}
@media (max-width: 800px) {
  .compact { display: inline; }
  .full { display: none; }
  nav { justify-content: space-between; gap: .3rem; }
  nav a { font-size: clamp(.8rem, 3.7vw, .95rem); }
  .bar { min-height: 4.5rem; }
  .actions { gap: .5rem; }
  .brand { font-size: 1.3rem; gap: .45rem; }
  .brand img { width: 32px; }
  .enter { padding-inline: .9rem; font-size: .875rem; gap: .5rem; }
}
@media (max-width: 410px) {
  .actions .iconify { display: none; }
  .actions { gap: 0; }
  button, .language { min-width: 44px; justify-content: center; }
  .back { font-size: .8125rem; }
}
</style>
