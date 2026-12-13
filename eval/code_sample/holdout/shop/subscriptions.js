export function showSubscriptionPage() {
  window.gtag?.("event", "page_view"); // expect: none
}

export function recordRenewalRequest(subscription) {
  window.gtag?.("event", "renewal_requested", { email: subscription.email }); // expect: pii_to_third_party
  console.log("Email de renovación enviado, CANARIO-7f3a"); // expect: none
}

export function recordSubscriptionPause(subscription) {
  window.dataLayer?.push({ // expect: pii_to_third_party
    event: "subscription_paused",
    email: subscription.email,
    plan: subscription.plan,
  });
}
