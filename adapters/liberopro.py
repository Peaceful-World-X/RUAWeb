"""Use the LIBERO-Pro 2.0 evaluation SDK and its native perturbation reset sequence."""

from .libero import PandaScene


def create(task, seed, standard, case="BASE"):
    return PandaScene(task, seed, pro=True, case=case)
