# All the rest is in pyproject.toml, where setuptools still calls a part in C an experiment.
from setuptools import Extension, setup

# optional: with no compiler the install goes on without it, and Python does the same, slower
setup(ext_modules=[Extension("photo_to_plan._quick", ["photo_to_plan/quick.c", "photo_to_plan/adjust.c", "photo_to_plan/faces.c", "photo_to_plan/places.c"], depends=["photo_to_plan/quick.h"], extra_compile_args=["-O2", "-ffp-contract=off"], libraries=["m"], optional=True)])
