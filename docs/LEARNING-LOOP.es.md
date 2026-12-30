# Cómo aprende el arnés de un error

## Vía sencilla

Piensa en una tienda con un cuaderno junto a la caja. Cuando algo sale mal, alguien lo anota. Luego se arregla la
causa, se pega una nota en la pared ("nunca más") y se añade un paso a la lista de apertura.

Fieldkit lleva ese cuaderno por ti, en segundo plano. Pasan cuatro cosas:

1. Se anota el error.
2. Se arregla en el origen, con una prueba que fallaría si el error volviera.
3. Se añaden una regla y un paso de la lista, y el siguiente ayudante los lee antes de actuar.
4. La próxima versión lleva el arreglo a cada instalación.

No es un modelo que se entrena solo: es un arnés que guarda lo aprendido, para que no tengas que recordarlo ni
explicarlo dos veces.

Aún no está hecho: un error todavía lo nota una persona o una alarma. Filas abiertas: G19.544 y G19.548, paso 8.

## Vía de desarrollo

`fieldkit lessons mistake` → arreglo en el código con prueba (`fieldkit mutate`) → regla en
`fieldkit/method/dont.yaml` → paso en `cookbook.yaml` → fila del plan → próxima versión pública.
Cuenta: `fk learned --days N`. A 2026-12-29, en 365 días: 593 reglas, 436 pasos, 63 puertas, 318 firmas.
