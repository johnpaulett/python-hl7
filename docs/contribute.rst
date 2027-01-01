Contributing
============

The source code is available at http://github.com/johnpaulett/python-hl7

Please fork and issue pull requests.  Generally any changes, bug fixes, or
new features should be accompanied by corresponding tests in our test
suite.


Testing
--------

The test suite is located in :file:`tests/` and can be run several ways.

It is recommended to run the full `tox <http://tox.testrun.org/>`_ suite so
that all supported Python versions are tested and the documentation is built
and tested.  We provide a :file:`Makefile` that uses ``uv`` to create a
virtual environment.  Initialize the environment and run tox::

    $ make init
    $ make tests
      py311: OK
      ...
      py315: OK
      docs: OK
      congratulations :)

To run the test suite with a specific Python interpreter::

    python -m unittest discover -t . -s tests

The documentation is built by tox, but you can manually build it with Python 3.13
or newer, which Sphinx needs, via::

   $ make docs
   ...
   Doctest summary
   ===============
      23 tests
       0 failures in tests
       0 failures in setup code
   ...


Formatting
----------

python-hl7 uses `ruff <https://docs.astral.sh/ruff/>`_ to enforce a coding
style.  To automatically format the code::

    $ make format

It is also recommended to run the lint checks with ``ruff``.
Commits should be free of warnings::

    $ make lint

Pull requests
-------------

Pull requests are squash merged, and the description becomes the commit
message. Write the title as a `conventional commit
<https://www.conventionalcommits.org/>`_ (``fix(util): ...``,
``feat(mllp): ...``, ``docs: ...``), and say in the description what changes
for users of the library. End it with ``Closes #N`` when there is an issue.

Leave out metadata added by tools, such as attribution comments, "Requested by"
lines, and links to private sessions or project threads. Saying that AI was used
is welcome.

Don't edit ``docs/changelog.rst`` in a pull request. Every pull request would
add a line in the same place and conflict with the others, so the changelog is
written when preparing a release.

Releases
--------

Releases are published to PyPI by the ``release`` GitHub Actions workflow,
using PyPI trusted publishing.

1. In a pull request, set the version, and in ``docs/changelog.rst`` write
   the entries for the changes since the last release and replace
   ``Unreleased`` with the release date.  The version lives only in
   ``pyproject.toml``; ``hl7.__version__`` is read from the installed package::

       $ make bump VERSION=0.5.1    # runs: uv version 0.5.1
       $ git log --format='%s%n%n%b' 0.5.0..main   # the changes to describe

2. After it is merged, create the release, which tags ``main``::

       $ gh release create 0.5.1 --generate-notes

3. Approve the ``pypi`` deployment in GitHub Actions.  The workflow checks the
   tag matches the package version, runs the tests, builds, and publishes.

4. Read the Docs activates the new tag with an automation rule, and ``stable``
   follows the newest release.  If the version has not appeared after a few
   minutes, rebuild ``latest`` from the project's Versions page, which makes
   Read the Docs pick up new tags.

Releases are not uploaded from a local machine.  ``make build`` builds the
sdist and wheel locally if you want to check them.

After a release, start the next development version, e.g.
``make bump VERSION=0.5.2.dev0``.
