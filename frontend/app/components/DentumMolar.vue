<script setup lang="ts">
const { locale } = useI18n()
const ru = computed(() => locale.value.startsWith('ru'))
const attribution = computed(() => ru.value ? 'Зуб 26 · Автор и лицензия иллюстрации' : 'Tooth 26 · Artwork credit and license')
</script>

<template>
  <div class="model">
    <svg
      class="dial"
      aria-hidden="true"
      viewBox="0 0 500 500"
      fill="none"
      stroke="currentColor"
    >
      <circle
        cx="250"
        cy="250"
        r="219"
        opacity=".32"
      />
      <circle
        cx="250"
        cy="250"
        r="188"
        stroke-dasharray="1.2 7"
        stroke-width="7"
        opacity=".34"
      />
      <path
        d="M18 250h26m412 0h26M250 18v26m0 412v26"
        opacity=".65"
      />
      <circle
        cx="60.34"
        cy="140.5"
        r="4"
        fill="currentColor"
      />
      <circle
        cx="390.77"
        cy="417.77"
        r="4"
        fill="currentColor"
      />
    </svg>
    <img
      src="/models/dentum-molar.webp"
      alt=""
      width="960"
      height="960"
      fetchpriority="high"
    >
    <svg
      class="pointer"
      aria-hidden="true"
      viewBox="0 0 500 500"
      fill="none"
      stroke="currentColor"
      stroke-width="1.5"
    >
      <path d="M281 163L356 88h101" />
      <circle
        cx="281"
        cy="163"
        r="11"
        fill="#fff"
        stroke-width="1"
      />
      <circle
        cx="281"
        cy="163"
        r="5"
        fill="currentColor"
      />
    </svg>
    <a
      class="label"
      href="/models/attribution.html"
      rel="license noopener"
      target="_blank"
      :title="attribution"
      :aria-label="attribution"
    >{{ ru ? 'Зуб 26' : 'Tooth 26' }}</a>
    <slot />
  </div>
</template>

<style scoped>
.model {
  position: relative;
  width: 100%;
  aspect-ratio: 1;
  isolation: isolate;
  color: var(--model-accent, #087b79);
}
.model::before {
  content: "";
  position: absolute;
  inset: -14%;
  background: radial-gradient(ellipse, #15bbaa42, transparent 70%);
  z-index: -1;
}
.model::after {
  content: "";
  position: absolute;
  inset: 86% 31% 5%;
  background: radial-gradient(ellipse, #09545855 0%, #09545818 48%, transparent 70%);
  filter: blur(8px);
  z-index: -1;
}
img { position: absolute; inset: 6% 8% auto; width: 84%; filter: drop-shadow(12px 18px 15px #016e7524); }
svg { position: absolute; inset: 0; width: 100%; }
.dial { opacity: .76; }
.label {
  color: inherit;
  text-decoration: none;
  padding-top: .5rem;
  position: absolute;
  left: 71.2%;
  bottom: 84.5%;
  font-size: clamp(.78rem, 1.15vw, 1rem);
  font-weight: 660;
  letter-spacing: .015em;
  text-align: center;
  width: 22%;
  white-space: nowrap;
}
.label:hover, .label:focus-visible { text-decoration: underline; text-underline-offset: 3px; }
</style>
