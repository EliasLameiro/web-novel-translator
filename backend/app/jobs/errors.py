class JobCancelled(Exception):
    """Cancelado durante la ejecución."""


class JobPreempted(Exception):
    """Desplazado por otro más prioritario; vuelve a la cola."""


class RetryLater(Exception):
    """Fallo temporal. `counts=False` no consume intentos (p. ej. 429)."""

    def __init__(self, message: str, delay_seconds: float, counts: bool = True) -> None:
        super().__init__(message)
        self.delay_seconds = delay_seconds
        self.counts = counts


class PermanentJobError(Exception):
    """Fallo definitivo (capítulo de pago, web bloqueada...)."""
