<script setup lang="ts">
import '~/assets/css/dentum-public.css'
import { landingCopy } from '~/constants/landing'

const { locale, t } = useI18n()
const { fullManualUrl } = useHelp()
const ru = computed(() => locale.value.startsWith('ru'))
const lang = computed(() => ru.value ? 'ru' : 'en')

const copy = computed(() => landingCopy[lang.value])
const featureIcons = ['i-lucide-calendar-clock', 'i-lucide-folder-heart', 'i-lucide-receipt-text', 'i-lucide-chart-no-axes-combined']
useLandingSeo(lang)

// This example only changes local UI state. It never reads or writes a clinic record.
const steps = ['confirmed', 'checked_in', 'in_treatment', 'completed'] as const
const icons = ['i-lucide-calendar-days', 'i-lucide-clipboard-check', 'i-lucide-stethoscope']
const step = ref(0)
const done = computed(() => step.value === steps.length - 1)
const status = computed(() => t(`appointments.status.${steps[step.value]}`, {}, { locale: lang.value }))
const action = computed(() => done.value
  ? copy.value.replay
  : t(`appointments.transitions.${steps[step.value + 1]}`, {}, { locale: lang.value }))
</script>

<template>
  <div
    class="dentum-public"
    :lang="lang"
    dir="ltr"
  >
    <a
      class="skip"
      href="#story"
    >{{ copy.skip }}</a>
    <DentumPublicHeader />
    <main id="story">
      <section class="hero">
        <div class="public-width spread">
          <div class="intro">
            <p class="eyebrow">
              {{ copy.category }}
            </p>
            <h1>
              {{ copy.headline }}
              <span>{{ copy.emphasis }}</span>
            </h1>
            <p class="description">
              {{ copy.description }}
            </p>
            <div class="actions">
              <NuxtLink
                to="/login"
                class="public-primary"
              >
                {{ copy.enter }}
                <UIcon name="i-lucide-arrow-right" />
              </NuxtLink>
              <a href="#workflow">
                {{ copy.explore }}
                <UIcon name="i-lucide-arrow-down" />
              </a>
            </div>
          </div>
          <DentumMolar>
            <div class="visit">
              <span class="symbol"><UIcon name="i-lucide-calendar-check-2" /></span>
              <div>
                <strong>10:30 – 11:00</strong>
                <span>{{ copy.service }}</span>
              </div>
            </div>
          </DentumMolar>
        </div>
      </section>

      <section
        id="features"
        class="public-width features"
        aria-labelledby="capabilities"
      >
        <h2 id="capabilities">
          {{ copy.capabilities }}
        </h2>
        <div class="feature-list">
          <article
            v-for="(feature, index) in copy.features"
            :key="feature.name"
          >
            <UIcon :name="featureIcons[index]!" />
            <h3>{{ feature.name }}</h3>
            <p>{{ feature.body }}</p>
          </article>
        </div>
        <p class="availability">
          {{ copy.availability }}
        </p>
      </section>

      <section
        id="treatment"
        class="treatment"
        aria-labelledby="plan-title"
      >
        <div class="public-width plan">
          <div>
            <h2 id="plan-title">
              {{ copy.path }}
            </h2>
            <ol>
              <li
                v-for="(stage, index) in copy.journey"
                :key="stage.name"
              >
                <span aria-hidden="true">{{ index + 1 }}</span>
                <h3>{{ stage.name }}</h3>
                <p>{{ stage.body }}</p>
              </li>
            </ol>
          </div>
          <figure class="record">
            <figcaption class="sample-label">
              <UIcon name="i-lucide-clipboard-list" />
              {{ copy.example }}
            </figcaption>
            <p>{{ copy.jaw }}</p>
            <div
              class="arch"
              aria-hidden="true"
            >
              <div
                v-for="number in [24, 25, 26, 27, 28]"
                :key="number"
                :class="{ marked: number === 26 }"
              >
                <svg
                  viewBox="0 0 64 64"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linejoin="round"
                  :class="{ premolar: number < 26 }"
                >
                  <path d="M7 24Q7 6 23 7Q32 9 40 7Q56 5 57 21L57 43Q56 60 39 57L23 57Q7 58 7 43Z" />
                  <path d="M11 12L23 23M53 11L41 23M11 53L23 41M53 53L41 41" />
                  <rect
                    x="22"
                    y="22"
                    width="20"
                    height="20"
                    rx="5"
                    :fill="number === 26 ? 'currentColor' : 'none'"
                  />
                </svg>
                {{ number }}
              </div>
            </div>
            <div class="finding">
              <span class="symbol">26</span>
              <div>
                <strong>{{ copy.condition }}</strong>
                <span>{{ copy.tooth }} · {{ copy.surface }}</span>
              </div>
            </div>
            <div class="booking">
              <UIcon name="i-lucide-calendar-check-2" />
              <div>
                <strong>{{ copy.procedure }}</strong>
                <span>{{ copy.visit }} · 14:00 – 14:45</span>
              </div>
            </div>
          </figure>
        </div>
      </section>

      <section
        id="workflow"
        class="public-width workflow"
        aria-labelledby="team-title"
      >
        <h2 id="team-title">
          {{ copy.team }}
        </h2>
        <p class="demo-hint">
          {{ copy.demoHint }}
        </p>
        <div class="team">
          <div class="roles">
            <button
              v-for="(role, index) in copy.roles"
              :key="index"
              type="button"
              :aria-pressed="step === index"
              aria-controls="preview"
              @click="step = index"
            >
              <UIcon :name="icons[index]!" />
              <span>
                <strong>{{ role.name }}</strong>
                <span class="role-summary">{{ role.body }}</span>
              </span>
              <UIcon name="i-lucide-chevron-right" />
            </button>
          </div>
          <div
            id="preview"
            class="preview"
          >
            <div class="sample">
              <div class="sample-label">
                <UIcon name="i-lucide-calendar-days" /> {{ copy.preview }}
              </div>
              <div class="patient">
                <span class="symbol">{{ ru ? 'АС' : 'AS' }}</span>
                <div>
                  <strong>{{ copy.name }}</strong>
                  <span>{{ copy.service }}</span>
                </div>
              </div>
              <div class="details">
                <span><UIcon name="i-lucide-clock-3" />10:30 – 11:00</span>
                <span><UIcon name="i-lucide-door-open" />{{ copy.room }}</span>
              </div>
              <div
                aria-live="polite"
                aria-atomic="true"
              >
                <p class="status">
                  <UIcon :name="done ? 'i-lucide-circle-check' : 'i-lucide-circle-dot'" />
                  {{ status }}
                </p>
                <span class="step-label">{{ done ? copy.finished : copy.roles[step]?.name }}</span>
              </div>
              <button
                type="button"
                class="public-primary"
                @click="step = done ? 0 : step + 1"
              >
                {{ action }}
                <UIcon :name="done ? 'i-lucide-rotate-ccw' : 'i-lucide-arrow-right'" />
              </button>
            </div>
          </div>
        </div>
      </section>

      <section
        id="questions"
        class="public-width questions"
      >
        <h2>{{ copy.faq }}</h2>
        <div>
          <details
            v-for="{ question, answer } in copy.questions"
            :key="question"
          >
            <summary>
              {{ question }}
              <UIcon name="i-lucide-plus" />
            </summary>
            <p>{{ answer }}</p>
          </details>
        </div>
      </section>
    </main>
    <footer>
      <div class="public-width">
        <span>© {{ new Date().getFullYear() }} Dentum</span>
        <DentumModelCredit />
        <a
          v-if="fullManualUrl"
          :href="fullManualUrl"
          target="_blank"
          rel="noopener noreferrer"
          class="mobile-manual"
        >
          {{ ru ? 'Руководство (EN)' : 'Manual' }}
        </a>
        <NuxtLink to="/login">
          {{ copy.enter }} <UIcon name="i-lucide-arrow-right" />
        </NuxtLink>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.skip { position: fixed; inset: 1rem auto auto 1rem; z-index: 10; background: var(--paper); padding: .75rem; transform: translateY(-180%); }
.skip:focus { transform: none; }
.hero {
  overflow: clip;
  border-bottom: 1px solid var(--line);
  background: linear-gradient(110deg, var(--paper) 10%, var(--wash) 50%, var(--sky));
}
.spread {
  display: grid;
  grid-template-columns: 51% 49%;
  align-items: center;
  padding-block: clamp(1.5rem, 3vw, 3rem);
}
.intro { padding-block: 2rem; z-index: 1; }
.eyebrow, .sample-label {
  display: flex;
  align-items: center;
  gap: .8rem;
  color: var(--accent);
  font-weight: 650;
  font-size: .81rem;
  letter-spacing: .08em;
  text-transform: uppercase;
}
.eyebrow::before { content: ""; width: 2rem; height: 2px; background: currentColor; }
h1 { margin: 1.6rem 0; font-size: clamp(2.65rem, 5.45vw, 4.75rem); line-height: 1.06; letter-spacing: -.053em; font-weight: 655; }
h1 span { display: block; color: var(--accent); }
.description { max-width: 29em; font-size: clamp(1rem, 1.32vw, 1.175rem); color: var(--sub); text-wrap: pretty; }
.actions, .actions a, .visit, .patient, .details, .details span, .status, footer a {
  display: flex;
  align-items: center;
  gap: .8rem;
}
.actions { flex-wrap: wrap; gap: 1rem 1.8rem; margin-top: 2.1rem; }
.actions a { min-height: 48px; font-weight: 600; }
.actions .iconify, .sample .iconify { font-size: 1.2rem; }
.visit, .sample {
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 18px;
  box-shadow: 0 18px 45px -12px #083d4527, 0 4px 16px #083d450a;
}
.visit {
  position: absolute;
  bottom: 19%;
  left: 0;
  padding: .95rem 1.3rem .95rem 1rem;
}
.symbol { display: grid; place-items: center; background: var(--tint); color: var(--accent); width: 46px; height: 46px; border-radius: 13px; }
.visit .iconify { font-size: 1.5rem; }
.visit strong, .patient strong, .roles strong { display: block; font-weight: 655; }
.visit div span, .patient div span { color: var(--sub); font-size: .875rem; }
.features, .plan, .workflow { padding-block: clamp(3.5rem, 5.5vw, 5rem); }
h2 { font-size: clamp(2rem, 3.5vw, 3rem); line-height: 1.12; letter-spacing: -.05em; font-weight: 640; text-wrap: balance; }
h3 { font-size: 1.16rem; font-weight: 655; line-height: 1.35; letter-spacing: -.025em; }
.feature-list { display: grid; grid-template-columns: repeat(4, 1fr); gap: clamp(1.5rem, 3vw, 3.3rem); margin-top: 2.4rem; }
.feature-list .iconify { color: var(--accent); font-size: 1.65rem; margin-bottom: .85rem; }
article p, li p, .demo-hint { color: var(--sub); margin-top: .55rem; text-wrap: pretty; }
.availability { margin-top: 2rem; border-top: 1px solid var(--line); padding-top: 1.2rem; color: var(--sub); font-size: .875rem; }
.treatment { background: var(--wash); border-block: 1px solid var(--line); }
.plan { display: grid; grid-template-columns: 1fr .9fr; gap: 8%; align-items: center; }
ol { margin-top: 2rem; }
li { position: relative; padding-inline-start: 3.2rem; }
li:not(:last-child) { padding-bottom: 1.75rem; }
li:not(:last-child)::before { content: ""; position: absolute; left: 1rem; top: 2rem; bottom: 0; border-left: 1px solid var(--line); }
li > span { position: absolute; left: 0; top: -.15rem; width: 2rem; height: 2rem; display: grid; place-items: center; background: var(--tint); border-radius: 50%; color: var(--accent); font-weight: 650; }
.record { padding: clamp(1.25rem, 3vw, 2.4rem); border-radius: 24px; border: 1px solid var(--line); background: var(--paper); box-shadow: 0 22px 55px -30px #083d4552; }
.record .sample-label { border-bottom: 1px solid var(--line); padding-bottom: 1.2rem; }
.record .iconify { font-size: 1.4rem; flex: none; }
.record p { margin: 1.45rem 0 .75rem; font-size: .8rem; color: var(--sub); text-align: center; }
.arch { display: grid; grid-template-columns: repeat(5, 1fr); gap: 2%; margin-bottom: 1.45rem; }
.arch > div { padding: .5rem 4%; color: var(--sub); font-size: .88rem; font-weight: 550; text-align: center; font-variant-numeric: tabular-nums; }
.arch svg { width: 100%; margin-bottom: .35rem; opacity: .65; }
.arch .premolar { transform: scaleX(.78); }
.arch .marked { border-radius: 12px; color: var(--accent); background: var(--tint); font-weight: 720; }
.marked svg { opacity: 1; }
.finding, .booking { display: flex; align-items: center; gap: 1rem; }
.finding .symbol { font-weight: 680; flex: none; }
.record strong { font-weight: 650; }
.record div > div > span { display: block; color: var(--sub); font-size: .875rem; }
.booking { border-top: 1px solid var(--line); padding-top: 1.1rem; margin-top: 1.1rem; }
.booking .iconify { color: var(--accent); margin-inline: calc((46px - 1.4rem) / 2); }
.demo-hint { max-width: 44rem; margin-top: 1rem; }
.team, .questions { display: grid; grid-template-columns: 43fr 51fr; gap: 6%; align-items: center; }
.team { margin-top: 2.6rem; }
.roles { display: grid; gap: .6rem; }
.roles button {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: start;
  text-align: start;
  gap: 1.2rem;
  padding: 1.35rem;
  border-radius: 18px;
  border: 1px solid transparent;
}
.roles button:hover { background: var(--wash); }
.roles button[aria-pressed=true] { background: var(--wash); border-color: var(--line); color: var(--accent); }
.roles .iconify { color: var(--accent); font-size: 1.55rem; margin-top: .18rem; }
.roles .iconify:last-child { font-size: 1.125rem; margin-top: .4rem; }
.roles strong, .patient strong { font-size: 1.2rem; }
.role-summary { display: block; color: var(--sub); margin-top: .35rem; }
.preview {
  border-radius: 26px;
  background: linear-gradient(135deg, var(--wash), var(--sky));
  padding: clamp(1rem, 3.6vw, 3.5rem);
}
.sample { padding: clamp(1.25rem, 2.4vw, 2rem); max-width: 26rem; margin-inline: auto; }
.sample-label { font-size: .73rem; }
.patient { margin-block: 1.5rem 1rem; }
.patient .symbol { border-radius: 50%; font-weight: 650; }
.details { gap: .6rem 1.5rem; flex-wrap: wrap; color: var(--sub); font-size: .9rem; padding-bottom: 1rem; border-bottom: 1px solid var(--line); }
.details span { gap: .45rem; }
.status { color: var(--accent); margin-top: 1rem; font-weight: 620; gap: .45rem; }
.step-label { display: block; min-height: 3.1em; font-size: .875rem; color: var(--sub); }
.sample button { width: 100%; min-height: 46px; padding: .62rem; }
.questions { border-top: 1px solid var(--line); padding-block: 4rem; align-items: start; }
details { border-bottom: 1px solid var(--line); }
summary { display: flex; justify-content: space-between; align-items: center; font-weight: 600; gap: 1rem; font-size: 1.125rem; padding-block: 1.15rem; list-style: none; }
summary::-webkit-details-marker { display: none; }
summary .iconify { font-size: 1.4rem; color: var(--accent); flex: none; }
details[open] .iconify { transform: rotate(45deg); }
details p { margin-bottom: 1.5rem; color: var(--sub); }
footer { background: var(--wash); border-top: 1px solid var(--line); }
footer div { padding-block: 1.6rem; display: flex; flex-wrap: wrap; gap: 1rem; justify-content: space-between; align-items: center; font-size: .875rem; }
footer a { font-weight: 620; min-height: 44px; }
.mobile-manual { display: none; }
@media (max-width: 975px) {
  .feature-list { grid-template-columns: 1fr 1fr; gap: 2rem; }
  .plan { gap: 4%; }
  .roles button { padding: 1rem; gap: .8rem; }
  .team { gap: 2%; grid-template-columns: 1fr 1fr; }
  .actions { gap: .5rem 1rem; font-size: .93rem; }
  .actions .public-primary { padding-inline: 1rem; }
  .visit { bottom: 14%; font-size: .9rem; padding: .8rem; }
  .visit div span { font-size: .8rem; }
}
@media (max-width: 800px) {
  .spread, .team, .questions, .plan { grid-template-columns: 100%; gap: 1.5rem; }
  .record { width: min(100%, 31rem); margin-inline: auto; }
  .spread { justify-items: center; gap: .25rem; }
  .intro { padding-block: 1.7rem 0; text-align: center; }
  .eyebrow, .actions { justify-content: center; }
  .eyebrow { font-size: .7rem; }
  .eyebrow::before { display: none; }
  h1 { font-size: clamp(1.9rem, 10.75vw, 4.5rem); margin-block: 1.1rem; }
  .description { margin-inline: auto; }
  .actions { margin-top: 1.35rem; }
  .visit { bottom: 2%; }
  .spread .model { max-width: 27rem; }
  .team { margin-top: 1.3rem; }
  .roles { gap: .3rem; }
  .roles button { align-items: center; padding: .85rem; }
  .roles strong { font-size: 1rem; }
  .roles .iconify { margin: 0; }
  .role-summary { font-size: .92rem; }
  .roles button[aria-pressed=false] .role-summary { display: none; }
  .questions { padding-block: 3rem; }
  footer .public-width :deep(small) { order: 3; width: 100%; }
  .mobile-manual { display: flex; }
}
@media (max-width: 580px) {
  .feature-list { grid-template-columns: 100%; gap: 1.65rem; margin-top: 1.7rem; }
  .feature-list article { position: relative; padding-left: 2.6rem; }
  .feature-list .iconify { position: absolute; left: 0; top: .1rem; font-size: 1.35rem; }
  h3 { font-size: 1.08rem; }
  article p, li p, .demo-hint { font-size: .94rem; }
  li { padding-inline-start: 2.7rem; }
  .record { padding: 1rem; }
  .record .sample-label { font-size: .67rem; }
}
@media (max-width: 400px) {
  .booking .iconify { margin-inline: calc((37px - 1.4rem) / 2); }
  .actions { flex-direction: column; }
  .actions a { width: 100%; justify-content: center; }
  .visit { gap: .45rem; padding: .6rem .7rem; }
  .symbol { width: 37px; height: 37px; }
  .preview { padding: .75rem; }
  .sample { padding: 1rem; }
  .sample button { font-size: .88rem; }
}
</style>
