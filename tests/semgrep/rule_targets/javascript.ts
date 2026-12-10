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

  // ruleid: rastro.js.console
  window.console.log(sample);
  // ruleid: rastro.js.console
  globalThis.console.error(sample);
  // ruleid: rastro.js.console
  window.console.info(sample);
  // ruleid: rastro.js.console
  console?.warn(sample);
  // ruleid: rastro.js.console
  window.console?.info(sample);
  // ruleid: rastro.js.console
  globalThis.console?.debug(sample);
  // ruleid: rastro.js.console
  window?.console.trace(sample);
  // ruleid: rastro.js.console
  window?.console?.error(sample);
  // ruleid: rastro.js.console
  globalThis?.console.warn(sample);
  // ruleid: rastro.js.console
  globalThis?.console?.info(sample);
  // ruleid: rastro.js.console
  console.info?.(sample);
  // ruleid: rastro.js.console
  globalThis?.console?.trace?.(sample);

  // ok: rastro.js.console, rastro.js.logger
  window?.console?.fatal?.(sample);

  // ruleid: rastro.js.logger
  this.logger.info(sample);
  // ruleid: rastro.js.logger
  logger?.info(sample);
  // ruleid: rastro.js.logger
  this.logger?.info(sample);
  // ruleid: rastro.js.logger
  logger.info?.(sample);

  // ruleid: rastro.js.segment
  window.analytics.track(sample);
  // ruleid: rastro.js.segment
  globalThis.analytics.track(sample);
  // ruleid: rastro.js.segment
  analytics?.track(sample);
  // ruleid: rastro.js.segment
  window?.analytics?.identify(sample);
  // ruleid: rastro.js.segment
  analytics.page?.(sample);

  // ruleid: rastro.js.mixpanel
  window.mixpanel.identify(sample);
  // ruleid: rastro.js.mixpanel
  mixpanel?.people.set(sample);
  // ruleid: rastro.js.mixpanel
  mixpanel.people?.set(sample);
  // ruleid: rastro.js.mixpanel
  window.mixpanel?.people?.set(sample);
  // ruleid: rastro.js.mixpanel
  globalThis?.mixpanel?.people?.set?.(sample);

  // ruleid: rastro.js.posthog
  window.posthog.capture(sample);
  // ruleid: rastro.js.posthog
  globalThis.posthog?.identify(sample);

  // ruleid: rastro.js.sentry
  window.Sentry.setUser(sample);
  // ruleid: rastro.js.sentry
  window?.Sentry?.setContext(sample);
  // ruleid: rastro.js.sentry
  Sentry.captureMessage?.(sample);

  // ruleid: rastro.js.amplitude
  window.amplitude.setUserId(sample);
  // ruleid: rastro.js.amplitude
  globalThis.amplitude?.track(sample);

  // ruleid: rastro.js.gtag
  gtag(sample);
  // ruleid: rastro.js.gtag
  window.gtag(sample);
  // ruleid: rastro.js.gtag
  globalThis.gtag(sample);
  // ruleid: rastro.js.gtag
  gtag?.(sample);
  // ruleid: rastro.js.gtag
  window.gtag?.(sample);
  // ruleid: rastro.js.gtag
  window?.gtag?.(sample);
  // ruleid: rastro.js.gtag
  globalThis?.gtag?.(sample);

  // ruleid: rastro.js.meta_pixel
  fbq(sample);
  // ruleid: rastro.js.meta_pixel
  window.fbq(sample);
  // ruleid: rastro.js.meta_pixel
  globalThis.fbq(sample);
  // ruleid: rastro.js.meta_pixel
  fbq?.(sample);
  // ruleid: rastro.js.meta_pixel
  window.fbq?.(sample);
  // ruleid: rastro.js.meta_pixel
  window?.fbq?.(sample);
  // ruleid: rastro.js.meta_pixel
  globalThis?.fbq?.(sample);

  // ruleid: rastro.js.data_layer
  window.dataLayer.push(sample);
  // ruleid: rastro.js.data_layer
  globalThis.dataLayer.push(sample);
  // ruleid: rastro.js.data_layer
  dataLayer?.push(sample);
  // ruleid: rastro.js.data_layer
  window.dataLayer?.push(sample);
  // ruleid: rastro.js.data_layer
  globalThis.dataLayer?.push(sample);
  // ruleid: rastro.js.data_layer
  window?.dataLayer?.push(sample);
  // ruleid: rastro.js.data_layer
  dataLayer.push?.(sample);

  // ok: rastro.js.data_layer
  window.foo.push(sample);
  // ok: rastro.js.data_layer
  foo.dataLayer.push(sample);

  // ok: rastro.js.segment
  foo.analytics.track(sample);

  // ok: rastro.js.gtag
  foo.gtag(sample);

  // ok: rastro.js.console, rastro.js.logger, rastro.js.segment, rastro.js.mixpanel, rastro.js.posthog, rastro.js.sentry, rastro.js.amplitude, rastro.js.gtag, rastro.js.meta_pixel, rastro.js.data_layer
  window.location.assign(sample);
}
