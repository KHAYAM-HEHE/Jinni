# Third-party content

## tldr-pages

`jinni/data/library.json.gz` and `jinni/data/library.npz` contain command examples from
[tldr-pages](https://github.com/tldr-pages/tldr), release v2.3.

- Copyright © 2014 the [tldr-pages team](https://github.com/orgs/tldr-pages/people) and
  [contributors](https://github.com/tldr-pages/tldr/graphs/contributors).
- Licensed under the [Creative Commons Attribution 4.0 International License](https://creativecommons.org/licenses/by/4.0/)
  (CC BY 4.0).

Changes made: the English pages for Linux, macOS, Windows and all systems were converted to JSON, help-only and very
long examples were left out, our own examples (`tools/library_extras.txt`) were added, and a search index was computed
from the descriptions. When Jinni suggests an example, it replaces the placeholders with values from your request or
with blanks. The tldr-pages team does not endorse Jinni.

To rebuild these files: `python tools/build_library.py tldr-pages.en.zip VERSION`.

Everything else in this repository is covered by [LICENSE](LICENSE).
