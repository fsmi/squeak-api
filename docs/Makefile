SPHINXBUILD = sphinx-build

SOURCEDIR = .
LOCALEDIR = $(SOURCEDIR)/locale
BUILDDIR = _build

LANG = en
SPHINXOPTS = -D language='$(LANG)'


html singlehtml latex man texinfo text doctest coverage linkcheck:
	$(SPHINXBUILD) -M "$@" "$(SOURCEDIR)" "$(BUILDDIR)" $(SPHINXOPTS)

clean:
	rm -rf "$(BUILDDIR)"


.PHONY: html singlehtml latex man texinfo text doctest coverage linkcheck clean
