<script setup lang="ts">
definePageMeta({ layout: false })
const { changeLocale } = useLocale()
await changeLocale('en')
</script>

<template>
  <DentumLanding />
</template>
