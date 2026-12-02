GRANT ALL PRIVILEGES ON veterinaria.* TO 'rastro'@'%';
GRANT ALL PRIVILEGES ON ecommerce.* TO 'rastro'@'%';
GRANT ALL PRIVILEGES ON colegio.* TO 'rastro'@'%';
GRANT ALL PRIVILEGES ON rrhh.* TO 'rastro'@'%';
GRANT ALL PRIVILEGES ON municipio.* TO 'rastro'@'%';

CREATE DATABASE permisos;
CREATE TABLE permisos.restringida (id INT PRIMARY KEY, correo VARCHAR(100));
INSERT INTO permisos.restringida (id, correo) VALUES
    (1, 'uno@correo.example'),
    (2, 'dos@correo.example');
GRANT SELECT (id) ON permisos.restringida TO 'rastro'@'%';

FLUSH PRIVILEGES;
