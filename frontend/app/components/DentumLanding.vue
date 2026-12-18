<script setup lang="ts">
import '~/assets/css/dentum-public.css'

const { locale, t } = useI18n()
const ru = computed(() => locale.value.startsWith('ru'))
const lang = computed(() => ru.value ? 'ru' : 'en')

const copy = computed(() => ru.value
  ? {
      pageTitle: 'Dentum — система для стоматологической клиники',
      skip: 'Перейти к содержимому',
      category: 'Для стоматологических клиник',
      headline: 'Вся клиника',
      emphasis: 'в одном окне',
      description: 'Планируйте приёмы, ведите карту пациента и отмечайте этапы лечения на одонтограмме. Врач, регистратор и ассистент видят один и тот же визит.',
      enter: 'Войти в Dentum',
      explore: 'Как это работает',
      service: 'Контрольный осмотр',
      team: 'Один приём, три роли',
      preview: 'Пример приёма',
      name: 'Анна Смирнова',
      room: 'Кабинет 2',
      roles: [
        { name: 'Регистратор', body: 'Находит запись в расписании, проверяет время и отмечает приход пациента.' },
        { name: 'Ассистент', body: 'Видит, кто ждёт приёма, готовит кабинет и приглашает пациента в кресло.' },
        { name: 'Стоматолог', body: 'Открывает карту, отмечает состояние зубов на одонтограмме и обновляет план лечения.' }
      ],
      finished: 'Визит завершён. Команда видит новый статус в расписании.',
      replay: 'Повторить пример',
      faq: 'Частые вопросы',
      questions: [
        ['Как получить доступ к Dentum?', 'Попросите администратора клиники создать учётную запись и назначить вам роль. Затем войдите с рабочей почтой и паролем.'],
        ['Где найти карту пациента?', 'Откройте раздел «Пациенты» и найдите человека по фамилии или телефону. Во время приёма можно перейти в карту прямо из расписания.'],
        ['Почему у коллег разные разделы?', 'Видимые разделы зависят от роли сотрудника и модулей, подключённых в клинике. Если нужный раздел недоступен, обратитесь к администратору.']
      ]
    }
  : {
      pageTitle: 'Dentum — software for dental clinics',
      skip: 'Skip to content',
      category: 'For dental clinics',
      headline: 'Your clinic,',
      emphasis: 'in one place',
      description: 'Schedule visits, update patient records and chart each stage of treatment. Dentists, receptionists and assistants share one view of every visit.',
      enter: 'Sign in to Dentum',
      explore: 'How it works',
      service: 'Follow-up visit',
      team: 'One visit, three roles',
      preview: 'Sample visit',
      name: 'Anna Smith',
      room: 'Room 2',
      roles: [
        { name: 'Receptionist', body: 'Find the appointment, check the time and mark the patient as arrived.' },
        { name: 'Assistant', body: 'Check who is waiting, prepare the room and seat the patient.' },
        { name: 'Dentist', body: 'Open the patient record, chart the teeth and update the treatment plan.' }
      ],
      finished: 'Visit complete. Everyone can see the new status on the schedule.',
      replay: 'Replay example',
      faq: 'Frequently asked questions',
      questions: [
        ['How do I get access to Dentum?', 'Ask your clinic administrator to create your account and assign a role. Then sign in with your work email and password.'],
        ['Where can I find a patient record?', 'Go to Patients and search by last name or phone number. During a visit, you can also open the record directly from the schedule.'],
        ['Why do my colleagues see different sections?', 'Available sections depend on your role and the modules enabled for your clinic. If you need a missing section, ask your administrator.']
      ]
    })

// This example only changes local UI state. It never reads or writes a clinic record.
const steps = ['confirmed', 'checked_in', 'in_treatment', 'completed'] as const
const icons = ['i-lucide-calendar-days', 'i-lucide-clipboard-check', 'i-lucide-stethoscope']
const step = ref(0)
const done = computed(() => step.value === steps.length - 1)
const status = computed(() => t(`appointments.status.${steps[step.value]}`, {}, { locale: lang.value }))
const action = computed(() => done.value
  ? copy.value.replay
  : t(`appointments.transitions.${steps[step.value + 1]}`, {}, { locale: lang.value }))

useSeoMeta({
  title: () => copy.value.pageTitle,
  description: () => copy.value.description,
  ogTitle: () => copy.value.pageTitle,
  ogDescription: () => copy.value.description,
  ogType: 'website'
})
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
        id="workflow"
        class="public-width workflow"
        aria-labelledby="capabilities"
      >
        <h2 id="capabilities">
          {{ copy.team }}
        </h2>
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
            v-for="([question, answer], index) in copy.questions"
            :key="index"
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
h1 { margin: 1.6rem 0; font-size: clamp(3rem, 5.95vw, 5.2rem); line-height: 1.03; letter-spacing: -.053em; font-weight: 655; }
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
.workflow { padding-block: clamp(3.5rem, 6vw, 6rem); }
h2 { font-size: clamp(2rem, 3.5vw, 3rem); line-height: 1.12; letter-spacing: -.05em; font-weight: 640; text-wrap: balance; }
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
@media (max-width: 975px) {
  .roles button { padding: 1rem; gap: .8rem; }
  .team { gap: 2%; grid-template-columns: 1fr 1fr; }
  .actions { gap: .5rem 1rem; font-size: .93rem; }
  .actions .public-primary { padding-inline: 1rem; }
  .visit { bottom: 14%; font-size: .9rem; padding: .8rem; }
  .visit div span { font-size: .8rem; }
}
@media (max-width: 800px) {
  .spread, .team, .questions { grid-template-columns: 100%; gap: 1.5rem; }
  .spread { justify-items: center; gap: .25rem; }
  .intro { padding-block: 1.7rem 0; text-align: center; }
  .eyebrow, .actions { justify-content: center; }
  .eyebrow { font-size: .7rem; }
  .eyebrow::before { display: none; }
  h1 { font-size: clamp(2.5rem, 11vw, 4.5rem); margin-block: 1.1rem; }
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
}
@media (max-width: 400px) {
  .actions { flex-direction: column; }
  .actions a { width: 100%; justify-content: center; }
  .visit { gap: .45rem; padding: .6rem .7rem; }
  .symbol { width: 37px; height: 37px; }
  .preview { padding: .75rem; }
  .sample { padding: 1rem; }
  .sample button { font-size: .88rem; }
}
</style>
