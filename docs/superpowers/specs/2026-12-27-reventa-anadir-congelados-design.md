# Meter congelados en la reventa

**Por qué.** Al activar la reventa, toda la plantilla queda congelada. Se quiere
dar salida a jugadores concretos sin apagar el modo (apagarlo borra el libro).
Es el inverso de «Sacar».

**Qué se ve.** Con la reventa activa, bajo «Dentro de la reventa», una lista
plegada «Plantilla congelada (N)». Se marcan varios y se envían juntos (el
Worker solo admite un disparo cada 2 minutos). No deja marcar más que plazas
libres. Confirma antes de enviar y avisa si hay titulares.

**Reglas.**

- El añadido ocupa plaza del cupo de 5 (`FLIP_MAX_OPEN`). Las pujas en curso
  también ocupan. El motor repite el control: lo que no cabe sigue congelado.
- Solo entra un id que esté en `frozen_ids`, con el libro activo.
- El alta se cierra en el ciclo siguiente a la orden, que es la misma
  actualización: ahí se conoce el valor de mercado. Si no está en plantilla o no
  tiene valor, sigue congelado.
- `buy_price` = valor de mercado de ese día y `added_by_hand: true`. No es lo que
  se pagó: la interfaz lo dice y el diario no lo suma como beneficio.
- Después es una posición más: se lista, se acepta desde VM +3% y le aplican las
  reglas de saldo negativo. Un titular también se vende.
- «Sacar» lo devuelve a congelados. Apagar el modo borra el libro, como siempre.

**No entra.** Proteger el once, cambiar el cupo, recuperar el precio pagado.

**Enfoques.**

1. *Orden nueva `flip_add` por el mismo camino que `flip_release`* (elegido):
   app → Worker → workflow → libro → motor. Reutiliza lo que hay. Obliga a
   redesplegar el Worker.
2. Apagar y encender excluyendo a esos jugadores: borra las compras abiertas.
3. Marcarlos solo en el navegador: el motor corre en Actions y no lo vería.

**Decidido por el usuario:** cuentan dentro de los 5.
