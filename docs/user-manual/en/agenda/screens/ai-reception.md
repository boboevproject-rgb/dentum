---
module: agenda
screen: ai-reception
route: /settings/ai-reception
related_endpoints:
  - GET /api/v1/agenda/reception/settings
  - PUT /api/v1/agenda/reception/settings
  - POST /api/v1/agenda/reception/preview
  - GET /api/v1/agenda/reception/analytics
  - GET /api/v1/agenda/reception/outbound/preview
  - GET /api/v1/agenda/reception/outbound/consents/{patient_id}
  - PUT /api/v1/agenda/reception/outbound/consents/{patient_id}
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

## Phone language and voice

Select Russian, English or Tajik for the clinic's line. For natural speech, enter an ElevenLabs API key and an authorized voice ID under **Channels**. ElevenLabs receives the text to speak. Tajik requires this provider. On inbound Tajik calls the first **1** authorizes short recordings for recognition. **0** requests staff without recording. Speak after the tone, up to 12 seconds per reply. Twilio records each reply and Dentum sends it to ElevenLabs for recognition, then requests its removal from Twilio. Review both providers' data retention and fees before use.

## Automatic reminders

Calls start disabled. Enable automatic replies and the phone channel first. In **Reminders**, record the patient's actual permission for the current number. Consent changes take effect immediately. A changed number needs new permission. Shared numbers and patients marked do not contact are excluded.

Check the saved queue preview, local time zone, daily limit and hours before enabling calls. Defaults are 24 hours ahead, 09:00 to 18:00 local time and 20 attempts per day. Only scheduled future visits qualify. The service makes at most one attempt per number per day and per appointment at the same time. Turning off replies or the phone channel disarms reminders until explicitly re-enabled.

The first **1** accepts the reminder. After hearing the appointment time, **1** confirms it and **2** requests follow-up without cancelling the visit. **0** requests staff and **9** opts out. Tajik reminders use keypad input. Russian and English reminders also accept short spoken responses.

## Call analytics

Choose 7, 30 or 90 days in the clinic's time zone. The inbound booking rate uses all incoming calls. The outbound confirmation rate uses all attempts. Answered calls can include voicemail. Average duration excludes missing values. The report shows daily trends, languages, outcomes and transfer reasons without phone numbers, recordings or transcripts.

## Requests for staff

Check this queue for requests for an operator, medical questions, unsupported attachments and failed deliveries. Follow up through the original channel and mark the request resolved. During a phone call, pressing **0** requests a staff member. Set a separate transfer number for live transfers. Disable automatic replies and restore the usual phone routing if the service is unavailable.
