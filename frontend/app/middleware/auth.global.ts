const SETUP_PATH = '/setup'

async function isSystemInitialized(): Promise<boolean> {
  // Carry the SSR result into hydration. A new browser visit must not
  // wait on a second round trip before enabling the login button.
  const initialized = useState('system:initialized', () => false)
  if (initialized.value) return true
  const config = useRuntimeConfig()
  const baseURL = import.meta.server ? config.apiBaseUrlServer : config.public.apiBaseUrl
  try {
    const res = await $fetch<{ data: { initialized: boolean } }>(
      '/api/v1/auth/setup/status',
      { baseURL }
    )
    initialized.value = res.data.initialized
  } catch {
    // Backend unreachable: don't trap the user on /setup — assume initialized
    // so they land on /login and hit the normal error path there.
    return true
  }
  return initialized.value
}

export default defineNuxtRouteMiddleware(async (to) => {
  // This credits page contains only the source and license of the public illustration.
  if (to.path === '/model-credits' || to.path === '/model-credits/') return

  const auth = useAuth()

  // ``/p/budget/<token>`` is the patient-facing budget view (ADR 0006),
  // authorized server-side via a token-scoped 2FA cookie; let it render.
  // ``/p/push/<token>`` is the patient push-subscribe view (notifications
  // T6), authorized server-side via the single-use token itself.
  // ``/p/check-in/<token>`` is the QR check-in landing (agenda layer,
  // signed 15-minute token, no account needed).
  const publicRoutes = ['/', '/login', SETUP_PATH, '/set-password', '/p/budget', '/p/push', '/p/check-in']
  const isPublicRoute = publicRoutes.some(route => to.path === route || to.path.startsWith(route + '/'))

  // Initialize auth state (fetch user if token exists) - works on server and client
  await auth.init()

  // Keep explicit language pages public even when setup is unfinished.
  // Signed-in staff keep their dashboard and their own interface language.
  if (/^\/(ru|en)\/?$/.test(to.path)) {
    return auth.isAuthenticated.value ? navigateTo('/') : undefined
  }

  if (auth.isAuthenticated.value) {
    // Authenticated users skip both the login page and the first-run wizard.
    if (to.path === '/login' || to.path === SETUP_PATH) return navigateTo('/')
    return
  }

  // The public product landing is available even before a clinic has
  // completed first-run setup. The setup wizard remains reachable at /setup.
  if (to.path === '/') return

  // Unauthenticated. A fresh system has no account yet → first-run wizard.
  if (!(await isSystemInitialized())) {
    return to.path === SETUP_PATH ? undefined : navigateTo(SETUP_PATH)
  }

  // System already initialized: the wizard is closed.
  if (to.path === SETUP_PATH) return navigateTo('/login')

  if (!isPublicRoute) return navigateTo('/login')
})
