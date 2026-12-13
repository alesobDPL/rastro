import logging

import posthog
import segment.analytics as analytics
import sentry_sdk
import structlog
from flask import Flask, request
from mixpanel import Mixpanel

app = Flask(__name__)
logger = logging.getLogger(__name__)
structured_logger = structlog.get_logger(__name__)
mixpanel = Mixpanel("proyecto-ficticio")

APPOINTMENT_SLOTS = ("09:30", "10:00", "11:30")


class ClinicAudit:
    def __init__(self):
        self.logger = logging.getLogger("vet.fichas")

    def record_access(self, owner_email, owner_allergy):
        self.logger.warning(  # expect: pii_in_logs sensitive
            "Ficha abierta para %s con alergia declarada %s", owner_email, owner_allergy
        )


@app.post("/consultas")
def schedule_appointment():
    appointment = request.get_json()
    customer = appointment["responsable"]
    customer_email = customer["email"]
    customer_id = customer["id"]

    # CANARIO-7f3a identifica la plantilla de confirmación de agenda.
    logging.info("Consulta agendada CANARIO-7f3a para %s", customer_email)  # expect: pii_in_logs
    logger.debug("Teléfono de confirmación: {}".format(customer["telefono"]))  # expect: pii_in_logs
    print(f"Recordatorio CANARIO-7f3a para {customer_email}")  # expect: pii_in_logs
    analytics.identify(customer_id, {"email": customer_email})  # expect: pii_to_third_party
    analytics.track(  # expect: pii_to_third_party
        customer_id, "Consulta agendada", {"email": customer_email, "hora": appointment["hora"]}
    )

    logger.info("Turnos publicados: %d", len(APPOINTMENT_SLOTS))  # expect: none
    logger.debug("Nombre de mascota: %s", appointment["mascota"]["nombre"])  # expect: none
    logger.info("Referencia de agenda", extra={"cliente_id": customer_id})  # expect: none
    logger.debug("email enviado")  # expect: none
    # logger.info("Correo del responsable: %s", customer_email)  # expect: none

    return {"estado": "agendada", "hora": appointment["hora"]}, 201


@app.post("/fichas/<record_id>")
def update_clinical_record(record_id):
    record = request.get_json()
    owner_email = record["email_dueno"]
    owner_allergy = record["alergia_dueno"]
    pet_diagnosis = record["diagnostico_mascota"]

    ClinicAudit().record_access(owner_email, owner_allergy)
    structured_logger.info(  # expect: pii_in_logs sensitive
        "Actualización de antecedente del dueño", email=owner_email, alergia=owner_allergy
    )
    logger.info(  # expect: pii_in_logs sensitive
        "Ficha de %s con diagnóstico veterinario %s", owner_email, pet_diagnosis
    )
    posthog.capture(  # expect: pii_to_third_party sensitive
        "Ficha actualizada",
        distinct_id=record_id,
        properties={"email_dueno": owner_email, "diagnostico_mascota": pet_diagnosis},
    )
    sentry_sdk.set_context(  # expect: pii_to_third_party sensitive
        "ficha", {"email_dueno": owner_email, "alergia_dueno": owner_allergy}
    )
    sentry_sdk.capture_message(  # expect: pii_to_third_party sensitive
        "Revisión de ficha de %s por alergia %s" % (owner_email, owner_allergy)
    )
    logger.debug("Fichas revisadas: %d", 1)  # expect: none

    return {"estado": "actualizada"}


@app.post("/facturas")
def issue_invoice():
    form = request.form
    billing_email = form["email"]
    customer_id = form["cliente_id"]
    logging.warning("Factura emitida a %s", request.form["email"])  # expect: pii_in_logs
    logger.info("Dirección de cobro: %s", form["direccion"])  # expect: pii_in_logs
    mixpanel.track(customer_id, "Factura emitida", {"email": billing_email})  # expect: pii_to_third_party
    mixpanel.people_set(customer_id, {"$email": billing_email})  # expect: pii_to_third_party

    logger.debug("Plantilla %s", form["email_template_id"])  # expect: none
    logger.info("Emisor %s", form["rut_empresa_emisora"])  # expect: none
    logger.debug("Lote de emisión", extra={"lote": "CANARIO-7f3a"})  # expect: none
    details = request.form
    logger.info(details)  # expect: out_of_scope

    return {"estado": "emitida"}, 201


@app.post("/taller-escolar/inscripciones")
def enroll_in_school_workshop():
    enrollment = request.json
    student_name = enrollment["nombre_alumno"]
    guardian_email = enrollment["email_apoderado"]
    logger.info("Inscripción al taller de %s", request.json)  # expect: pii_in_logs sensitive
    print(f"Inscripción escolar de {student_name} confirmada a {guardian_email}")  # expect: pii_in_logs sensitive
    analytics.track(  # expect: pii_to_third_party sensitive
        enrollment["inscripcion_id"],
        "Inscripción al taller escolar",
        {"nombre_alumno": student_name, "email_apoderado": guardian_email},
    )
    record_workshop_confirmation(guardian_email)
    logger.info("Cupos del taller de tenencia responsable: %d", 20)  # expect: none

    return {"estado": "inscrita"}, 201


def record_workshop_confirmation(destination):
    logger.info("Confirmación del taller para %s", destination)  # expect: out_of_scope
