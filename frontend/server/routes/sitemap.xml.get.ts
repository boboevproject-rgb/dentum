export default defineEventHandler((event) => {
  const origin = new URL(useRuntimeConfig(event).public.siteUrl).origin
  setHeader(event, 'Content-Type', 'application/xml; charset=utf-8')
  // Only canonical guest URLs. The root also serves a private dashboard.
  return `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>${origin}/ru</loc></url>
  <url><loc>${origin}/en</loc></url>
</urlset>`
})
