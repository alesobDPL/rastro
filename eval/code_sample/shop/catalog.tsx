import * as amplitude from "@amplitude/analytics-browser";
import * as Sentry from "@sentry/react";
import mixpanel from "mixpanel-browser";
import posthog from "posthog-js";
import { useEffect } from "react";

type CatalogUser = { email: string };
type Product = { sku: string; name: string };
type EventProperties = Record<string, string>;

declare global {
  var analytics: {
    page(name: string, properties: EventProperties): void;
    track(event: string, properties?: EventProperties): void;
  } | undefined;

  interface Window {
    dataLayer?: EventProperties[];
    gtag?: (command: "event", event: string, properties: EventProperties) => void;
    fbq?: (command: "trackCustom", event: string, properties: EventProperties) => void;
  }
}

const products: Product[] = [
  { sku: "EST-LUNA", name: "Estante Luna" },
  { sku: "BAN-NIEBLA", name: "Bandeja Niebla" },
];

function recordCatalogView(user?: CatalogUser) {
  window.console.log("Catálogo abierto CANARIO-7f3a"); // expect: none
  if (!user) {
    analytics?.track("page_view"); // expect: none
    return;
  }

  const { email } = user;
  globalThis.analytics?.page("Catálogo de la cuenta", { email }); // expect: pii_to_third_party
  mixpanel.identify(user.email); // expect: pii_to_third_party
  posthog.identify(user.email, { email }); // expect: pii_to_third_party
  amplitude.setUserId(user?.email); // expect: pii_to_third_party
  Sentry.setUser({ email }); // expect: pii_to_third_party
  globalThis.console.info(`Catálogo CANARIO-7f3a abierto por ${user.email}`); // expect: pii_in_logs
}

function selectProduct(product: Product, user?: CatalogUser) {
  console.debug("Nombre del producto", product.name); // expect: none
  console.info("Código del catálogo", { producto: { nombre: product.name } }); // expect: none
  window.console.debug("Producto seleccionado", { sku: product.sku }); // expect: none
  if (!user) {
    return;
  }

  window.console.log("Selección de catálogo", user.email); // expect: pii_in_logs
  globalThis.analytics?.track("Producto seleccionado", { email: user.email }); // expect: pii_to_third_party
  mixpanel.track("Selección de catálogo", { email: user.email, sku: product.sku }); // expect: pii_to_third_party
  posthog.capture("Producto seleccionado", { email: user.email, sku: product.sku }); // expect: pii_to_third_party
  amplitude.track("Producto seleccionado", { email: user.email }); // expect: pii_to_third_party
  window.gtag?.("event", "select_item", { email: user.email }); // expect: pii_to_third_party
  window.fbq?.("trackCustom", "CatalogInterest", { email: user.email }); // expect: pii_to_third_party
  window.dataLayer?.push({ event: "catalog_selection", email: user.email }); // expect: pii_to_third_party
  console.log("email enviado"); // expect: none
  // console.warn(`Correo del comprador: ${user.email}`); // expect: none
}

export function Catalog({ user }: { user?: CatalogUser }) {
  useEffect(() => {
    recordCatalogView(user);
  }, [user]);

  return (
    <main>
      <h1>Catálogo</h1>
      <ul>
        {products.map((product) => (
          <li key={product.sku}>
            <button type="button" onClick={() => selectProduct(product, user)}>
              {product.name}
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}

export function DemoCatalog() {
  return <Catalog user={{ email: "lina.roble@example.com" }} />;
}
