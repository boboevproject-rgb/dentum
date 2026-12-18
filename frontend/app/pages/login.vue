<script setup lang="ts">
import '~/assets/css/dentum-public.css'

definePageMeta({ layout: 'guest' })

const { t, locale } = useI18n()
const auth = useAuth()
const toast = useToast()
const ru = computed(() => locale.value.startsWith('ru'))
const title = computed(() => ru.value ? 'Вход в Dentum' : 'Sign in to Dentum')
useSeoMeta({ title, robots: 'noindex' })

const emailInput = ref<HTMLInputElement>()
const passwordInput = ref<HTMLInputElement>()
const ready = ref(false)
onMounted(() => {
  ready.value = true
})
const isLoading = ref(false)
const showPassword = ref(false)
const email = ref('')
const password = ref('')
const formError = ref('')
const emailError = ref('')
const passwordError = ref('')

function validate() {
  emailError.value = ''
  passwordError.value = ''
  if (!email.value.trim()) {
    emailError.value = 'auth.emailRequired'
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value.trim())) {
    emailError.value = 'auth.emailInvalid'
  }
  if (!password.value) passwordError.value = 'auth.passwordRequired'
  if (!emailError.value && !passwordError.value) return true
  nextTick(() => {
    const invalid = emailError.value ? emailInput : passwordInput
    invalid.value?.focus()
  })
  return false
}

function loginError(error: unknown) {
  const err = error as { statusCode?: number, status?: number, message?: string }
  const status = err?.statusCode ?? err?.status
  if (err?.message === 'Session unavailable') return 'auth.sessionExpired'
  if (!status) return 'auth.networkError'
  if (status >= 500) return 'auth.serverError'
  if (status === 403) return 'auth.accountInactive'
  if (status === 429) return 'auth.tooManyAttempts'
  if ([400, 401, 422].includes(status)) return 'auth.invalidCredentials'
  return 'auth.unknownError'
}

async function onSubmit() {
  if (isLoading.value) return
  formError.value = ''
  if (!validate()) return

  isLoading.value = true
  showPassword.value = false
  try {
    await auth.login({ email: email.value.trim(), password: password.value })
    if (!auth.isAuthenticated.value) {
      formError.value = 'auth.sessionExpired'
      return
    }
    await navigateTo('/', { replace: true })
    toast.add({ title: t('auth.loginSuccess'), color: 'success' })
  } catch (error: unknown) {
    formError.value = loginError(error)
  } finally {
    isLoading.value = false
  }
}

watch(email, () => {
  emailError.value = ''
  formError.value = ''
})
watch(password, () => {
  passwordError.value = ''
  formError.value = ''
})
</script>

<template>
  <div class="dentum-public sign-in">
    <DentumPublicHeader login />
    <main class="public-width">
      <div class="art">
        <DentumMolar />
        <DentumModelCredit />
      </div>
      <section class="access">
        <h1>{{ title }}</h1>
        <p class="intro">
          {{ ru ? 'Используйте рабочую почту и пароль, которые вы получили в клинике.' : 'Use your clinic email address and password.' }}
        </p>
        <form
          method="post"
          novalidate
          :aria-busy="isLoading"
          @submit.prevent="onSubmit"
        >
          <p
            v-if="formError"
            class="form-error"
            role="alert"
          >
            <UIcon name="i-lucide-circle-alert" />
            {{ t(formError) }}
          </p>

          <div>
            <label for="email">{{ ru ? 'Электронная почта' : t('auth.email') }}</label>
            <div class="field">
              <UIcon name="i-lucide-mail" />
              <input
                id="email"
                ref="emailInput"
                v-model="email"
                type="email"
                name="email"
                placeholder="name@example.com"
                autocomplete="username"
                autocapitalize="none"
                spellcheck="false"
                :aria-invalid="!!emailError"
                :aria-describedby="emailError ? 'email-error' : undefined"
                :disabled="isLoading"
                required
              >
            </div>
            <p
              v-if="emailError"
              id="email-error"
              class="error"
              role="alert"
            >
              {{ t(emailError) }}
            </p>
          </div>
          <div>
            <label for="password">{{ t('auth.password') }}</label>
            <div class="field">
              <UIcon name="i-lucide-lock-keyhole" />
              <input
                id="password"
                ref="passwordInput"
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                name="password"
                autocomplete="current-password"
                :aria-invalid="!!passwordError"
                :aria-describedby="passwordError ? 'password-error' : undefined"
                :disabled="isLoading"
                required
              >
              <button
                type="button"
                class="reveal"
                :disabled="isLoading"
                :aria-label="ru ? 'Показать пароль' : 'Show password'"
                :aria-pressed="showPassword"
                aria-controls="password"
                @click="showPassword = !showPassword"
              >
                <UIcon :name="showPassword ? 'i-lucide-eye-off' : 'i-lucide-eye'" />
              </button>
            </div>
            <p
              v-if="passwordError"
              id="password-error"
              class="error"
              role="alert"
            >
              {{ t(passwordError) }}
            </p>
          </div>
          <button
            type="submit"
            class="public-primary"
            :disabled="!ready || isLoading"
          >
            {{ isLoading ? (ru ? 'Входим…' : 'Signing in…') : t('auth.loginButton') }}
            <UIcon :name="isLoading ? 'i-lucide-hourglass' : 'i-lucide-arrow-right'" />
          </button>
        </form>
        <DemoCredentialsHint />
        <p class="support">
          {{ ru ? 'Забыли пароль? Обратитесь к администратору клиники, чтобы восстановить доступ.' : 'Forgot your password? Ask your clinic administrator to restore access.' }}
        </p>
      </section>
    </main>
  </div>
</template>

<style scoped>
.sign-in { display: flex; flex-direction: column; }
main { flex: 1; display: grid; grid-template-columns: 1fr 1fr; align-items: center; gap: 4%; padding-block: 2rem; }
.art {
  background: linear-gradient(145deg, var(--wash), var(--sky));
  border: 1px solid var(--line);
  overflow: clip;
  text-align: center;
  border-radius: 30px;
  padding: 2rem;
}
.art :deep(small) { display: block; max-width: 25em; margin: 1rem auto 0; }
.access { width: min(100%, 25rem); justify-self: center; }
h1 { font-size: clamp(2.05rem, 3.4vw, 2.5rem); font-weight: 660; line-height: 1.15; letter-spacing: -.045em; }
.intro, .support { color: var(--sub); }
.intro { margin-top: .8rem; text-wrap: pretty; }
.support { margin-top: 1.65rem; border-top: 1px solid var(--line); padding-top: 1.4rem; font-size: .875rem; }
form { display: grid; gap: 1.35rem; margin-top: 1.9rem; }
label { display: block; font-weight: 590; margin-bottom: .4rem; font-size: .93rem; }
.field { position: relative; display: flex; align-items: center; }
input {
  width: 100%;
  min-height: 52px;
  border-radius: 12px;
  padding: .75rem 1rem .75rem 2.8rem;
  border: 1px solid color-mix(in srgb, var(--sub) 42%, var(--paper));
  background: var(--paper);
}
input::placeholder { color: var(--sub); }
input[aria-invalid=true] { border-color: var(--color-danger-accent); }
#password { padding-right: 3.1rem; }
.field > .iconify, .reveal { position: absolute; color: var(--sub); }
.field > .iconify { left: 1rem; pointer-events: none; }
.reveal { right: 4px; display: grid; place-items: center; width: 44px; height: 44px; border-radius: 10px; }
.reveal:hover { background: var(--wash); }
.iconify { font-size: 1.15rem; flex: none; }
.error, .form-error { font-size: .875rem; color: var(--color-danger-text); }
.error { margin-top: .45rem; }
.form-error { display: flex; gap: .65rem; padding: .85rem; border-radius: 12px; background: var(--color-danger-soft); }
.form-error .iconify { margin-top: .12rem; }
.public-primary { margin-top: .4rem; }
@media (max-width: 800px) {
  main { grid-template-columns: 100%; align-items: start; padding-top: clamp(3rem, 10svh, 6rem); }
  .art { display: none; }
}
</style>
