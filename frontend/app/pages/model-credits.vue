<script setup lang="ts">
import '~/assets/css/dentum-public.css'

definePageMeta({ layout: false })

const { locale } = useI18n()
const ru = computed(() => locale.value.startsWith('ru'))
useSeoMeta({
  title: () => ru.value ? 'Иллюстрация зуба · Dentum' : 'Tooth illustration · Dentum',
  robots: 'noindex'
})
</script>

<template>
  <div class="dentum-public">
    <main>
      <img
        src="/models/dentum-molar.webp"
        width="128"
        height="128"
        alt=""
      >
      <h1 lang="en">
        Maxillary First Molar
      </h1>
      <p lang="en">
        University of Dundee, School of Dentistry
      </p>
      <p>
        <a href="https://sketchfab.com/3d-models/maxillary-first-molar-e719a474ef7e4bd7abec508f85f1e984">Sketchfab</a> ·
        <a href="https://github.com/sameralseedbth-Dental/dental-3d-models">GitHub</a> ·
        <a
          rel="license"
          href="https://creativecommons.org/licenses/by/4.0/"
        >CC BY 4.0</a>
      </p>
      <p v-if="ru">
        Для иллюстрации Dentum мы сгладили сетку модели, изменили её масштаб, ориентацию и материал, выбрали новый ракурс и освещение.
      </p>
      <p v-else>
        For the Dentum illustration we smoothed the mesh, adjusted scale and orientation, replaced the material and changed the camera angle and lighting.
      </p>
    </main>
  </div>
</template>

<style scoped>
main { max-width: 38rem; margin: 0 auto; padding: 8vh 1.5rem; line-height: 1.6; }
h1 { margin-top: 1rem; font-size: 1.65rem; line-height: 1.25; font-weight: 650; }
p { margin: 1rem 0; }
a { color: var(--accent); text-decoration: underline; text-underline-offset: .2em; }
</style>
