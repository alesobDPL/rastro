CREATE TYPE estado AS ENUM ('CENTINELA_ENUM');
CREATE TABLE mascotas (
    diagnostico_mascota TEXT DEFAULT 'CENTINELA_DEFAULT',
    CHECK (diagnostico_mascota <> 'CENTINELA_CHECK')
);
INSERT INTO mascotas VALUES ('CENTINELA_INSERT');
COMMENT ON COLUMN mascotas.diagnostico_mascota IS 'CENTINELA_COMMENT';
DO $bloque$
BEGIN
    RAISE NOTICE 'CENTINELA_DOLLAR';
END
$bloque$;
