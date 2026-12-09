import express from "express";
import pino from "pino";

export const app = express();
const logger = pino({ name: "tienda" });

app.use(express.json());

app.post("/clientes", (req, res) => {
  const { email, phone, customerId } = req.body;
  if (!email || !phone) {
    return res.status(400).json({ error: "Indica el correo y el teléfono" });
  }

  logger.info(req.body); // expect: pii_in_logs
  logger.debug({ email }, "Preparando bienvenida"); // expect: pii_in_logs
  console.info(`Alta confirmada para ${req.body.email}`); // expect: pii_in_logs
  logger.info({ cliente_id: customerId }, "Referencia de alta"); // expect: none
  logger.debug({ email_template_id: "bienvenida-v2" }, "Plantilla seleccionada"); // expect: none
  // logger.info({ email }, "Correo de bienvenida"); // expect: none

  return res.status(201).json({ estado: "registrado" });
});

app.post("/carro/pago", (req, res) => {
  const { cart, billing, paymentApproved } = req.body;
  const email = billing.email;
  logger.info({ items: cart.items.length }, "Unidades en el carro"); // expect: none
  logger.debug({ paymentApproved, lote: "CANARIO-7f3a" }, "Resultado del pago"); // expect: none
  if (!paymentApproved) {
    logger.warn( // expect: pii_in_logs
      { email, direccion: billing.address },
      "Pago rechazado",
    );
    return res.status(402).json({ error: "El pago fue rechazado" });
  }

  console.info(`Recibo CANARIO-7f3a para ${email}`); // expect: pii_in_logs
  logger.info({ total: cart.total, moneda: cart.currency }, "Total pagado"); // expect: none
  return res.json({ estado: "pagado", total: cart.total });
});

app.patch("/cuenta", (req, res) => {
  const { user } = req.body;
  logger.debug(user); // expect: pii_in_logs
  logger.info({ phone: user.phone }, "Actualización de contacto de la cuenta"); // expect: pii_in_logs
  recordAccountUpdate(req.body);
  return res.json({ estado: "actualizada" });
});

function recordAccountUpdate(payload: unknown) {
  logger.info(payload, "Solicitud de actualización de cuenta"); // expect: out_of_scope
}
