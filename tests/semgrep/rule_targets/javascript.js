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
