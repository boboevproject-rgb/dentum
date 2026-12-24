import { landingCopy } from '~/constants/landing'

export function useLandingSeo(lang: ComputedRef<'ru' | 'en'>) {
  const origin = new URL(useRuntimeConfig().public.siteUrl).origin
  const url = computed(() => `${origin}/${lang.value}`)
  const copy = computed(() => landingCopy[lang.value])
  const image = `${origin}/models/dentum-molar.webp`
  const imageAlt = computed(() => lang.value === 'ru' ? 'Dentum — модель зуба 26' : 'Dentum — model of tooth 26')

  useSeoMeta({
    title: () => copy.value.pageTitle,
    description: () => copy.value.meta,
    robots: 'index, follow, max-image-preview:large',
    ogSiteName: 'Dentum',
    ogType: 'website',
    ogLocale: () => lang.value === 'ru' ? 'ru_RU' : 'en_US',
    ogUrl: url,
    ogTitle: () => copy.value.pageTitle,
    ogDescription: () => copy.value.meta,
    ogImage: image,
    ogImageAlt: imageAlt,
    twitterCard: 'summary',
    twitterTitle: () => copy.value.pageTitle,
    twitterDescription: () => copy.value.meta,
    twitterImage: image,
    twitterImageAlt: imageAlt
  })

  useHead(() => ({
    htmlAttrs: { lang: lang.value, dir: 'ltr' },
    link: [
      { rel: 'canonical', href: url.value },
      { rel: 'alternate', hreflang: 'ru', href: `${origin}/ru` },
      { rel: 'alternate', hreflang: 'en', href: `${origin}/en` },
      { rel: 'alternate', hreflang: 'x-default', href: `${origin}/` }
    ],
    script: [{
      key: 'dentum-public-data',
      type: 'application/ld+json',
      // Only public text from the two language files, never session data.
      textContent: JSON.stringify({
        '@context': 'https://schema.org',
        '@graph': [
          {
            '@type': 'WebSite',
            '@id': `${origin}/#website`,
            'url': `${origin}/`,
            'name': 'Dentum',
            'inLanguage': ['ru', 'en']
          },
          {
            '@type': 'WebApplication',
            '@id': `${origin}/#dentum`,
            'name': 'Dentum',
            'url': url.value,
            'description': copy.value.meta,
            'image': image,
            'applicationCategory': 'BusinessApplication',
            'operatingSystem': 'Web',
            'inLanguage': lang.value,
            'featureList': copy.value.features.map(feature => feature.name)
          },
          {
            '@type': 'FAQPage',
            '@id': `${url.value}#questions`,
            'name': copy.value.faq,
            'inLanguage': lang.value,
            'isPartOf': { '@id': `${origin}/#website` },
            'about': { '@id': `${origin}/#dentum` },
            'mainEntity': copy.value.questions.map(({ question, answer }) => ({
              '@type': 'Question',
              'name': question,
              'acceptedAnswer': { '@type': 'Answer', 'text': answer }
            }))
          }
        ]
      }).replaceAll('<', '\\u003c')
    }]
  }))
}
