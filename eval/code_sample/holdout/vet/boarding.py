import logging

import analytics
from flask import Blueprint, request

boarding = Blueprint("boarding", __name__)
logger = logging.getLogger(__name__)


@boarding.post("/hotel/check-in")
def check_in():
    booking = request.get_json()
    customer_id = booking["customer_id"]
    pet = booking["pet"]

    logger.info("Ingreso al hotel, correo del titular: %s", booking["owner_email"])  # expect: pii_in_logs
    logger.info("Nombre de la mascota en la ficha: %s", pet["name"])  # expect: none
    logger.debug("Referencia interna del cliente: %s", customer_id)  # expect: none
    logger.info("Noches reservadas: %d", len(booking["nights"]))  # expect: none
    analytics.track(  # expect: pii_to_third_party sensitive
        customer_id,
        "hotel_check_in",
        {"pet_allergies": pet["allergies"]},
    )
    return {"status": "checked_in"}, 201


@boarding.post("/guarderia/check-in")
def check_in_daycare():
    booking = request.get_json()
    analytics.identify(booking["customer_id"], {"email": booking["owner_email"]})  # expect: pii_to_third_party
    return {"status": "checked_in"}, 201
