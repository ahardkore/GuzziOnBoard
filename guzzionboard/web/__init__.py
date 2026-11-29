"""Marker package for the workstation UI as an installed wheel ships it.

The page itself lives at ``web/`` in the repository root, because that same
directory is the static site GitHub Pages serves. A wheel cannot reference
that path, so ``setup.py`` copies the tree here at build time and
:func:`guzzionboard.resources.web_root` already looks for it in this package.

Nothing imports this module; the ``__init__.py`` exists so setuptools treats
the directory as a package and copy the assets into it.
"""
