import logging

import sentry_sdk

logger = logging.getLogger(__name__)


def record_vaccine_reminder(reminder):
    # CANARIO-7f3a identifica el escenario ficticio de recordatorios.
    logging.warning(f"Recordatorio pendiente para {reminder['owner_email']}")  # expect: pii_in_logs
    logger.debug("Plantilla seleccionada: %s", reminder["email_template_id"])  # expect: none
    sentry_sdk.set_context(  # expect: pii_to_third_party sensitive
        "vaccine_reminder",
        {
            "owner_email": reminder["owner_email"],
            "pet_vaccine": reminder["pet_vaccine"],
            "due_date": reminder["due_date"],
        },
    )
