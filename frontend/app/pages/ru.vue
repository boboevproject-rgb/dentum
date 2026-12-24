<script setup lang="ts">
definePageMeta({ layout: false })
const { changeLocale } = useLocale()
await changeLocale('ru')
</script>

<template>
  <DentumLanding />
</template>
