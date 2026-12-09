import sentry_sdk
import structlog
from flask import Blueprint, request

camp = Blueprint("camp", __name__)
logger = structlog.get_logger(__name__)


def format_confirmation(registration):
    return "Confirmación de inscripción para {guardian_email}".format(**registration)


@camp.post("/camp/registrations")
def register_camper():
    registration = request.get_json()

    logger.info("Inscripción al campamento", child_name=registration["child_name"])  # expect: pii_in_logs sensitive
    logger.warning(  # expect: pii_in_logs sensitive
        "Ficha de salud del campamento recibida",
        child_allergies=registration["child_allergies"],
        guardian_email=registration["guardian_email"],
    )
    sentry_sdk.set_extra("camp_child", registration["child_name"])  # expect: pii_to_third_party sensitive
    # logger.debug("Ficha completa", details=registration)  # expect: none

    confirmation = format_confirmation(registration)
    logger.info("Confirmación preparada", message=confirmation)  # expect: out_of_scope
    return {"status": "registered"}, 201
