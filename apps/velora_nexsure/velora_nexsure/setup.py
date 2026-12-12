"""Install and migrate hooks."""
import logging


def _starter():
    try:
        from velora_nexsure.starter_masters import seed_masters
        seed_masters()
    except Exception:                                             # best effort: never stop an install or migrate
        logging.getLogger(__name__).exception("NexSure starter masters could not be added")


def after_install():
    from velora_nexsure.print_setup import install_formats
    install_formats()
    _starter()


def after_migrate():
    from velora_nexsure.print_setup import install_formats
    install_formats()
    _starter()
