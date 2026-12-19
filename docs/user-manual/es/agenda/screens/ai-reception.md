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

# Recepcionista con IA

El administrador de la clínica puede abrir **Ajustes → Integraciones → Recepcionista con IA**. Todos los canales están desactivados al principio. El acceso requiere el permiso del sistema `admin.clinic.write`.

1. Escribe un saludo y añade la información aprobada por la clínica, un dato por línea. La integración opcional con OpenAI ayuda a elegir una respuesta. Evita incluir datos de pacientes.
2. Para ofrecer citas, elige al profesional y revisa su horario, la zona horaria de la clínica, la duración y el gabinete. El paciente debe confirmar la cita propuesta antes de que aparezca en la agenda.
3. Introduce las credenciales en la sección de canales y guarda los cambios. Copia la URL de cada canal en los ajustes de la cuenta correspondiente de WhatsApp Business, Instagram o Twilio Voice. Mantén las claves en privado.
4. Prueba una conversación en la vista previa. La simulación no envía mensajes ni reserva citas. Verifica cada canal por separado con una cuenta de prueba antes de atender a pacientes.

La transcripción de mensajes de voz en ruso se activa por separado con la misma clave de OpenAI. Al activarla se envía el audio a OpenAI. Informa primero a los pacientes. En el chat se exige la confirmación final por escrito. En una llamada se admite la voz o la tecla 1. Comprueba el desvío y la identificación de llamadas con tu operador móvil o de telefonía fija.

## Solicitudes para el personal

Revisa las peticiones de atención personal, consultas médicas, archivos no admitidos y errores de envío. Contacta con el paciente por el canal original y marca la solicitud como resuelta. Durante una llamada, la tecla **0** permite pedir asistencia. Configura un número de transferencia distinto para pasar la llamada al personal. Si el servicio falla, desactiva las respuestas automáticas y restablece el desvío telefónico habitual.
