"""All the rest is in pyproject.toml. Here: the part in Rust (`quick/`), built with cargo when there is one."""
import glob
import os
import shutil
import subprocess
from pathlib import Path

from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext
from setuptools.errors import CompileError


class Cargo(build_ext):
    def build_extension(self, ext):
        try:
            subprocess.run([os.environ.get("CARGO", "cargo"), "build", "--release", "--locked", "--manifest-path", "quick/Cargo.toml", "--target-dir", self.build_temp], check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            raise CompileError(f"without the part in Rust, all works, slower: {e}") from e
        built = next(p for n in ("libquick.so", "libquick.dylib", "quick.dll") if (p := Path(self.build_temp, "release", n)).is_file())
        to = Path(self.get_ext_fullpath(ext.name))
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(built, to)


# optional: with no cargo the install goes on without it, and Python does the same, slower
setup(cmdclass={"build_ext": Cargo}, ext_modules=[Extension("photo_to_plan._quick", [*glob.glob("quick/src/*.rs"), "quick/Cargo.toml", "quick/Cargo.lock"], optional=True)])
