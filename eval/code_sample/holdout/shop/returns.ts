import * as Sentry from "@sentry/node";
import { Router } from "express";

type ReturnRequest = {
  email: string;
  product: { name: string };
  reason: string;
};

const issuerCompanyRut = "00.000.000-0";

export const returns = Router();

returns.post("/returns", (req, res) => {
  const { email, product }: ReturnRequest = req.body;

  globalThis.console.info(`Devolución solicitada por ${email}`); // expect: pii_in_logs
  console.debug("Formulario de devolución", req.body); // expect: pii_in_logs
  console.info("Producto devuelto", product.name); // expect: none
  console.debug("RUT de la empresa emisora de la nota de crédito", issuerCompanyRut); // expect: none
  Sentry.setUser({ email }); // expect: pii_to_third_party

  res.status(202).json({ status: "pending_review" });
});
