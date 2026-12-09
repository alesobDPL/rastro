type Sample = { label: string };

function syntheticCalls(sample: Sample): void {
  // ruleid: rastro.js.console
  console.info(sample.label);

  // ruleid: rastro.js.logger
  winston.info({ label: sample.label });
  // ok: rastro.js.logger
  console.fatal(sample.label);

  // ruleid: rastro.js.segment
  analytics.track("example", sample);

  // ruleid: rastro.js.mixpanel
  mixpanel.people.set(sample);

  // ruleid: rastro.js.posthog
  posthog.capture("example", sample);

  // ruleid: rastro.js.sentry
  Sentry.setContext("example", sample);

  // ruleid: rastro.js.amplitude
  amplitude.track("example", sample);

  // ruleid: rastro.js.gtag
  gtag("event", "example", sample);

  // ruleid: rastro.js.meta_pixel
  fbq("track", "example", sample);

  // ruleid: rastro.js.data_layer
  dataLayer.push(sample);
}
