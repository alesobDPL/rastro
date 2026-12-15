CREATE TABLE mascotas (
    id SERIAL PRIMARY KEY,
    nombre_mascota TEXT,
    especie TEXT
);

ALTER TABLE mascotas ADD COLUMN diagnostico_mascota TEXT;
