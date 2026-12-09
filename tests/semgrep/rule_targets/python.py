def synthetic_calls():
    # ruleid: rastro.python.logging
    logging.debug(sample_event)
    # ruleid: rastro.python.logging
    logging.info(msg=sample_event)
    # ruleid: rastro.python.logging
    logger.warning(sample_event)
    # ruleid: rastro.python.logging
    logger.warn(sample_event)
    # ruleid: rastro.python.logging
    logger.error(sample_event)
    # ruleid: rastro.python.logging
    logger.exception(sample_event)
    # ruleid: rastro.python.logging
    logger.critical(sample_event)
    # ruleid: rastro.python.logging
    logger.log(sample_level, sample_event, sample_context)
    # ruleid: rastro.python.logging
    structlog.get_logger().info(sample_field=sample_value)
    # ok: rastro.python.logging
    logger.setLevel(sample_level)
    # ok: rastro.python.logging
    logger.info(sample_event)  # nosemgrep: rastro.python.logging

    # ruleid: rastro.python.print
    print(sample_value)
    # ruleid: rastro.python.print
    print(file=sample_stream)
    # ok: rastro.python.print
    print()

    # ruleid: rastro.python.segment
    analytics.track(sample_user, sample_event)
    # ruleid: rastro.python.segment
    analytics.track(event=sample_event)
    # ruleid: rastro.python.segment
    analytics.identify(sample_user)
    # ok: rastro.python.segment
    analytics.page(sample_event)
    # ok: rastro.python.mixpanel
    analytics.people_set(user=sample_user)

    # ruleid: rastro.python.mixpanel
    mixer.track(sample_user, sample_event)
    # ruleid: rastro.python.mixpanel
    mixer.track(event_name=sample_event)
    # ruleid: rastro.python.mixpanel
    mixer.people_set(sample_user, sample_properties)
    # ok: rastro.python.mixpanel
    mixer.people_delete(sample_user)

    # ruleid: rastro.python.posthog
    posthog.capture(distinct_id=sample_user, properties=sample_properties)
    # ruleid: rastro.python.posthog
    posthog.identify(sample_user)
    # ok: rastro.python.mixpanel
    posthog.track(sample_user, sample_event)
    # ok: rastro.python.mixpanel
    posthog.people_set(distinct_id=sample_user)
    # ok: rastro.python.posthog
    posthog.flush(sample_context)

    # ruleid: rastro.python.sentry
    sentry_sdk.set_user(user=sample_user)
    # ruleid: rastro.python.sentry
    sentry_sdk.set_context(sample_context, sample_properties)
    # ruleid: rastro.python.sentry
    sentry_sdk.set_extra(sample_field, sample_value)
    # ruleid: rastro.python.sentry
    sentry_sdk.capture_message(sample_event)
    # ok: rastro.python.sentry
    sentry_sdk.init(sample_options)


class Example:
    def synthetic_call(self):
        # ruleid: rastro.python.logging
        self.logger.info(msg=sample_event)
        # ruleid: rastro.python.mixpanel
        self.mixpanel.track(event_name=sample_event)
