---
module: agenda
screen: ai-reception
route: /settings/ai-reception
related_endpoints:
  - GET /api/v1/agenda/reception/settings
  - PUT /api/v1/agenda/reception/settings
  - POST /api/v1/agenda/reception/preview
  - GET /api/v1/agenda/reception/handoffs
  - POST /api/v1/agenda/reception/handoffs/{thread_id}/resolve
related_permissions: []
related_paths:
  - backend/app/modules/agenda/frontend/pages/settings/ai-reception.vue
  - backend/app/modules/agenda/reception/router.py
last_verified_commit: 1a8a78451f201184e15e372da807d0d1b10ff4ab
---

# AI receptionist

Clinic administrators can open **Settings → Integrations → AI receptionist**. All channels start disabled. Access requires the core permission `admin.clinic.write`.

1. Write a greeting and enter the clinic's approved answers, one fact per line. The optional OpenAI integration helps select an approved answer. Keep patient details out of this list.
2. To offer appointments, select a professional and check their working hours, the clinic time zone, duration and room. The patient must confirm the proposed appointment before it appears in the schedule.
3. Enter credentials under **Channels** and save. Copy the separate callback URL for each WhatsApp Business, Instagram or Twilio Voice account into the provider's settings. Keep keys private.
4. Test a conversation in the preview. The preview cannot contact patients or book appointments. Verify one channel at a time with a test account before using it with patients.

Voice messages in Russian can be transcribed with a separate switch and the same OpenAI key. Enabling it sends audio to OpenAI. Inform patients first. Patients must type their final booking confirmation in a chat. A regular phone call accepts speech or key 1. Check forwarding and caller ID with your mobile or landline provider.

## Requests for staff

Check this queue for requests for an operator, medical questions, unsupported attachments and failed deliveries. Follow up through the original channel and mark the request resolved. During a phone call, pressing **0** requests a staff member. Set a separate transfer number for live transfers. Disable automatic replies and restore the usual phone routing if the service is unavailable.
