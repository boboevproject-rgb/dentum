<script setup lang="ts">
const { locale } = useI18n()
</script>

<template>
  <small>
    <a
      href="https://sketchfab.com/3d-models/maxillary-first-molar-e719a474ef7e4bd7abec508f85f1e984"
      target="_blank"
      rel="noopener noreferrer"
    >Maxillary First Molar</a> · University of Dundee ·
    <a
      href="https://creativecommons.org/licenses/by/4.0/"
      target="_blank"
      rel="noopener noreferrer"
    >CC BY 4.0</a> · {{ locale.startsWith('ru') ? 'Изменены сетка и материал' : 'Modified mesh and material' }}
  </small>
</template>

<style scoped>
small { font-size: .75rem; color: var(--sub); }
a { white-space: nowrap; text-decoration: underline; text-underline-offset: 3px; }
</style>
