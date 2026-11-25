"""Processo dedicado de tarefas agendadas (container 'worker')."""
from .core.config import settings
from .core.db import init_db
from .core.logging import setup_logging
from .scheduler import run_forever

if __name__ == "__main__":
    setup_logging(settings.log_level)
    init_db()
    run_forever()
