// ruleid: rastro.js.console
console.log(sampleValue, sampleContext);
// ruleid: rastro.js.console
console.info(sampleValue);
// ruleid: rastro.js.console
console.warn(sampleValue);
// ruleid: rastro.js.console
console.error(sampleValue);
// ruleid: rastro.js.console
console.debug(sampleValue);
// ruleid: rastro.js.console
console.trace(sampleValue);
// ok: rastro.js.console, rastro.js.logger
console.fatal(sampleValue);

// ruleid: rastro.js.logger
pino.debug(sampleValue);
// ruleid: rastro.js.logger
pino.info(sampleValue);
// ruleid: rastro.js.logger
winston.warn(sampleValue);
// ruleid: rastro.js.logger
winston.error(sampleValue);
// ruleid: rastro.js.logger
pino.fatal(sampleValue);
// ruleid: rastro.js.logger
pino.trace(sampleValue);
// ok: rastro.js.logger
winston.configure(sampleOptions);

// ruleid: rastro.js.segment
analytics.track(sampleEvent, { sampleValue });
// ruleid: rastro.js.segment
analytics.identify(sampleUser);
// ruleid: rastro.js.segment
analytics.page(samplePage);
// ok: rastro.js.segment
analytics.ready(sampleCallback);

// ruleid: rastro.js.mixpanel
mixpanel.track(sampleEvent, sampleProperties);
// ruleid: rastro.js.mixpanel
mixpanel.identify(sampleUser);
// ruleid: rastro.js.mixpanel
mixpanel.people.set(sampleProperties);
// ok: rastro.js.mixpanel
mixpanel.people.unset(sampleField);

// ruleid: rastro.js.posthog
posthog.capture(sampleEvent, sampleProperties);
// ruleid: rastro.js.posthog
posthog.identify(sampleUser);
// ok: rastro.js.posthog
posthog.register(sampleProperties);

// ruleid: rastro.js.sentry
Sentry.setUser(sampleUser);
// ruleid: rastro.js.sentry
Sentry.setContext(sampleContext, sampleProperties);
// ruleid: rastro.js.sentry
Sentry.setExtra(sampleField, sampleValue);
// ruleid: rastro.js.sentry
Sentry.captureMessage(sampleEvent);
// ok: rastro.js.sentry
Sentry.init(sampleOptions);

// ruleid: rastro.js.amplitude
amplitude.track(sampleEvent);
// ruleid: rastro.js.amplitude
amplitude.setUserId(sampleUser);
// ok: rastro.js.amplitude
amplitude.init(sampleOptions);

// ruleid: rastro.js.gtag
gtag("event", sampleEvent, sampleProperties);
// ok: rastro.js.gtag
gtag();

// ruleid: rastro.js.meta_pixel
fbq("track", sampleEvent, sampleProperties);
// ok: rastro.js.meta_pixel
fbq();

// ruleid: rastro.js.data_layer
dataLayer.push({ event: sampleEvent, sampleValue });
// ok: rastro.js.data_layer
otherQueue.push(sampleEvent);

// ruleid: rastro.js.console
window.console.log(sampleValue);
// ruleid: rastro.js.console
globalThis.console.error(sampleValue);
// ruleid: rastro.js.console
window.console.info(sampleValue);
// ruleid: rastro.js.console
console?.warn(sampleValue);
// ruleid: rastro.js.console
window.console?.info(sampleValue);
// ruleid: rastro.js.console
globalThis.console?.debug(sampleValue);
// ruleid: rastro.js.console
window?.console.trace(sampleValue);
// ruleid: rastro.js.console
window?.console?.error(sampleValue);
// ruleid: rastro.js.console
globalThis?.console.warn(sampleValue);
// ruleid: rastro.js.console
globalThis?.console?.info(sampleValue);
// ruleid: rastro.js.console
console.info?.(sampleValue);
// ruleid: rastro.js.console
globalThis?.console?.trace?.(sampleValue);

// ok: rastro.js.console, rastro.js.logger
window?.console?.fatal?.(sampleValue);

// ruleid: rastro.js.logger
this.logger.info(sampleValue);
// ruleid: rastro.js.logger
logger?.info(sampleValue);
// ruleid: rastro.js.logger
this.logger?.info(sampleValue);
// ruleid: rastro.js.logger
logger.info?.(sampleValue);

// ruleid: rastro.js.segment
window.analytics.track(sampleValue);
// ruleid: rastro.js.segment
globalThis.analytics.track(sampleValue);
// ruleid: rastro.js.segment
analytics?.track(sampleValue);
// ruleid: rastro.js.segment
window?.analytics?.identify(sampleValue);
// ruleid: rastro.js.segment
analytics.page?.(sampleValue);

// ruleid: rastro.js.mixpanel
window.mixpanel.identify(sampleValue);
// ruleid: rastro.js.mixpanel
mixpanel?.people.set(sampleValue);
// ruleid: rastro.js.mixpanel
mixpanel.people?.set(sampleValue);
// ruleid: rastro.js.mixpanel
window.mixpanel?.people?.set(sampleValue);
// ruleid: rastro.js.mixpanel
globalThis?.mixpanel?.people?.set?.(sampleValue);

// ruleid: rastro.js.posthog
window.posthog.capture(sampleValue);
// ruleid: rastro.js.posthog
globalThis.posthog?.identify(sampleValue);

// ruleid: rastro.js.sentry
window.Sentry.setUser(sampleValue);
// ruleid: rastro.js.sentry
window?.Sentry?.setContext(sampleValue);
// ruleid: rastro.js.sentry
Sentry.captureMessage?.(sampleValue);

// ruleid: rastro.js.amplitude
window.amplitude.setUserId(sampleValue);
// ruleid: rastro.js.amplitude
globalThis.amplitude?.track(sampleValue);

// ruleid: rastro.js.gtag
gtag(sampleValue);
// ruleid: rastro.js.gtag
window.gtag(sampleValue);
// ruleid: rastro.js.gtag
globalThis.gtag(sampleValue);
// ruleid: rastro.js.gtag
gtag?.(sampleValue);
// ruleid: rastro.js.gtag
window.gtag?.(sampleValue);
// ruleid: rastro.js.gtag
window?.gtag?.(sampleValue);
// ruleid: rastro.js.gtag
globalThis?.gtag?.(sampleValue);

// ruleid: rastro.js.meta_pixel
fbq(sampleValue);
// ruleid: rastro.js.meta_pixel
window.fbq(sampleValue);
// ruleid: rastro.js.meta_pixel
globalThis.fbq(sampleValue);
// ruleid: rastro.js.meta_pixel
fbq?.(sampleValue);
// ruleid: rastro.js.meta_pixel
window.fbq?.(sampleValue);
// ruleid: rastro.js.meta_pixel
window?.fbq?.(sampleValue);
// ruleid: rastro.js.meta_pixel
globalThis?.fbq?.(sampleValue);

// ruleid: rastro.js.data_layer
window.dataLayer.push(sampleValue);
// ruleid: rastro.js.data_layer
globalThis.dataLayer.push(sampleValue);
// ruleid: rastro.js.data_layer
dataLayer?.push(sampleValue);
// ruleid: rastro.js.data_layer
window.dataLayer?.push(sampleValue);
// ruleid: rastro.js.data_layer
globalThis.dataLayer?.push(sampleValue);
// ruleid: rastro.js.data_layer
window?.dataLayer?.push(sampleValue);
// ruleid: rastro.js.data_layer
dataLayer.push?.(sampleValue);

// ok: rastro.js.data_layer
window.foo.push(sampleValue);
// ok: rastro.js.data_layer
foo.dataLayer.push(sampleValue);

// ok: rastro.js.segment
foo.analytics.track(sampleValue);

// ok: rastro.js.gtag
foo.gtag(sampleValue);

// ok: rastro.js.console, rastro.js.logger, rastro.js.segment, rastro.js.mixpanel, rastro.js.posthog, rastro.js.sentry, rastro.js.amplitude, rastro.js.gtag, rastro.js.meta_pixel, rastro.js.data_layer
window.location.assign(sampleValue);
