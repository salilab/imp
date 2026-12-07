Documenting your code {#documenting}
=====================

%IMP is documented using `doxygen`. See
[Documenting your code in doxygen](http://www.doxygen.nl/manual/docblocks.html)
to get started. We use `//!` and `/**` ... `*/` blocks for documentation.
You are encouraged to use Doxygen's
[markdown support](http://www.doxygen.nl/manual/markdown.html) as much as possible.

Python code should provide Python doc strings. We automatically convert these
into a form Doxygen can parse, so you can use Doxygen commands in them.

For consistency, please follow these punctuation conventions:

- Brief descriptions (`\\brief`, or a single-line `//!` comment) should be
  a single sentence ending with a period,
  e.g. `\\brief Restrain the distance between two particles.`
  (This also matches the convention for Python doc strings.)

- Descriptions of function parameters and return values (`\\param`,
  `\\tparam`, `\\return`) are generally phrases rather than full sentences,
  so should not end with a period,
  e.g. `\\param radius the radius of the sphere, in angstroms`.
  If such a description consists of more than one sentence, end every
  sentence with a period.

All headers not in internal directories are parsed through
`doxygen`. Any function that you do not want documented (for example,
because it is not well tested), hide by surrounding with

    #ifndef IMP_DOXYGEN
    void messy_poorly_thought_out_function();
    #endif

We provide a number of extra Doxygen commands to aid in producing nice
%IMP documentation.

- To mark that some part of the API has not yet been well planned and may change
  use `\\unstable{Classname}`. The documentation will include a disclaimer
  and the class or function will be added to a list of unstable classes. It is
  generally better to simply hide such things from `doxygen`.

- To mark a method as not having been well tested yet, use
  `\\untested{Classname}`.

- To mark a method as not having been implemented, use
  `\\unimplemented{Classname}`.

Each %IMP module has a top-level `%README.md` which is also parsed
by Doxygen; it includes the names of the authors and
a description of what the module is supposed to do.

Building the target `IMP-doc` (e.g. by running `make IMP-doc`) will build
documentation for all of the modules, while the `IMP.foobar-doc` target
will build documentation only for the `foobar` module.
